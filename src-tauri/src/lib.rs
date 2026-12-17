use rand::{rngs::OsRng, RngCore};
use serde::{Deserialize, Serialize};
use std::io::{Read, Write};
use std::time::Duration;
use std::{
    fs::{self, OpenOptions},
    net::TcpListener,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
};
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    WindowEvent,
};
use tauri::{Emitter, Manager, RunEvent, State, WebviewUrl, WebviewWindowBuilder};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

const CREATE_NO_WINDOW: u32 = 0x08000000;

struct BackendState {
    child: Mutex<Option<Child>>,
    port: u16,
    token: String,
    #[cfg(target_os = "windows")]
    _job: BackendJob,
}

// An OS-owned job closes the entire sidecar tree even when a dev rebuild kills the host.
// This also covers the Windows virtualenv launcher and Playwright's owned driver/browser.
#[cfg(target_os = "windows")]
struct BackendJob(*mut std::ffi::c_void);
#[cfg(target_os = "windows")]
unsafe impl Send for BackendJob {}
#[cfg(target_os = "windows")]
unsafe impl Sync for BackendJob {}

#[cfg(target_os = "windows")]
#[repr(C)]
#[derive(Default)]
struct JobBasicLimits {
    process_time: i64,
    job_time: i64,
    flags: u32,
    min_working_set: usize,
    max_working_set: usize,
    active_processes: u32,
    affinity: usize,
    priority: u32,
    scheduling: u32,
}
#[cfg(target_os = "windows")]
#[repr(C)]
#[derive(Default)]
struct JobExtendedLimits {
    basic: JobBasicLimits,
    io: [u64; 6],
    process_memory: usize,
    job_memory: usize,
    peak_process_memory: usize,
    peak_job_memory: usize,
}
#[cfg(target_os = "windows")]
#[link(name = "kernel32")]
extern "system" {
    fn CreateJobObjectW(
        attributes: *mut std::ffi::c_void,
        name: *const u16,
    ) -> *mut std::ffi::c_void;
    fn SetInformationJobObject(
        job: *mut std::ffi::c_void,
        class: i32,
        info: *const std::ffi::c_void,
        length: u32,
    ) -> i32;
    fn AssignProcessToJobObject(job: *mut std::ffi::c_void, process: *mut std::ffi::c_void) -> i32;
    fn CloseHandle(handle: *mut std::ffi::c_void) -> i32;
}
#[cfg(target_os = "windows")]
impl BackendJob {
    fn attach(child: &Child) -> Result<Self, String> {
        use std::os::windows::io::AsRawHandle;
        let job = Self(unsafe { CreateJobObjectW(std::ptr::null_mut(), std::ptr::null()) });
        if job.0.is_null() {
            return Err("Could not create the backend process boundary".into());
        }
        let mut limits = JobExtendedLimits::default();
        // KILL_ON_JOB_CLOSE (0x2000) ends the whole backend tree with Mavo. BREAKAWAY_OK
        // (0x0800) lets a program the person asked for, such as a Blender window opened by a
        // project run, start outside the boundary so quitting Mavo never closes it on unsaved
        // work. Only a process that asks to break away does; everything else stays inside.
        limits.basic.flags = 0x2000 | 0x0800;
        let configured = unsafe {
            SetInformationJobObject(
                job.0,
                9,
                &limits as *const _ as *const _,
                std::mem::size_of::<JobExtendedLimits>() as u32,
            )
        };
        let assigned = if configured != 0 {
            unsafe { AssignProcessToJobObject(job.0, child.as_raw_handle()) }
        } else {
            0
        };
        if assigned == 0 {
            return Err("Could not attach the backend to its Windows process boundary".into());
        }
        Ok(job)
    }
}
#[cfg(target_os = "windows")]
impl Drop for BackendJob {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe {
                CloseHandle(self.0);
            }
        }
    }
}

#[derive(Clone, Deserialize, Serialize)]
struct ReminderPayload {
    #[serde(default)]
    kind: String,
    id: String,
    #[serde(default)]
    crew_id: Option<String>,
    crew_name: String,
    message: String,
    scheduled_for: String,
    #[serde(default)]
    preview: bool,
    // A one-time task's question: which task and step it is, so the desktop answers it there.
    // Without these, serde dropped them on the way to the popup, and a reply went to a Crew
    // ("Crew not found").
    #[serde(default)]
    task_run_id: Option<String>,
    #[serde(default)]
    task_step_id: Option<String>,
    // An agent's question: the answers it offers, as buttons on the alert.
    #[serde(default)]
    choices: Vec<String>,
    // The changes waiting for the person's OK, each shown with Approve and Deny. Dropped here,
    // an agent asked "Confirm these additions?" on an alert with nothing to confirm with.
    #[serde(default)]
    waiting: Vec<String>,
    // One of Mavo's own alerts (a reply goes to Mavo's chat, not to an agent).
    #[serde(default)]
    from_mavo: bool,
}

struct ReminderOverlayState {
    pending: Mutex<Option<ReminderPayload>>,
}

#[derive(Serialize)]
struct BackendConfig {
    base_url: String,
    token: String,
}

#[tauri::command]
fn backend_config(state: State<'_, BackendState>) -> BackendConfig {
    BackendConfig {
        base_url: format!("http://127.0.0.1:{}", state.port),
        token: state.token.clone(),
    }
}

#[tauri::command]
fn open_github_url(url: String) -> Result<(), String> {
    let parsed = tauri::Url::parse(&url).map_err(|_| "Invalid GitHub URL")?;
    let parts: Vec<_> = parsed.path().split('/').collect();
    let install = parts.len() == 5
        && parts[1] == "apps"
        && !parts[2].is_empty()
        && parts[2]
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-')
        && parts[3] == "installations"
        && parts[4] == "new";
    if parsed.scheme() != "https"
        || parsed.host_str() != Some("github.com")
        || parsed.port().is_some()
        || parsed.username() != ""
        || parsed.password().is_some()
        || parsed.query().is_some()
        || parsed.fragment().is_some()
        || !(parsed.path() == "/login/device"
            || parsed.path() == "/settings/apps/authorizations"
            || install)
    {
        return Err("Only approved GitHub authorization URLs can be opened".into());
    }
    #[cfg(target_os = "windows")]
    Command::new("rundll32.exe")
        .args(["url.dll,FileProtocolHandler", &url])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|_| "Could not open the default browser")?;
    #[cfg(not(target_os = "windows"))]
    return Err("Browser sign-in is currently supported on Windows".into());
    Ok(())
}

#[tauri::command]
fn open_google_url(url: String) -> Result<(), String> {
    let parsed = tauri::Url::parse(&url).map_err(|_| "Invalid Google URL")?;
    let allowed = parsed.scheme() == "https"
        && match parsed.host_str() {
            Some("accounts.google.com") => parsed.path() == "/o/oauth2/v2/auth",
            Some("console.cloud.google.com") => true,
            Some("myaccount.google.com") => parsed.path().starts_with("/connections"),
            _ => false,
        };
    if !allowed || parsed.username() != "" || parsed.password().is_some() {
        return Err("Only approved account sign-in and setup URLs can be opened".into());
    }
    #[cfg(target_os = "windows")]
    Command::new("rundll32.exe")
        .args(["url.dll,FileProtocolHandler", &url])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|_| "Could not open the default browser")?;
    #[cfg(not(target_os = "windows"))]
    return Err("Google browser sign-in is currently supported on Windows".into());
    Ok(())
}

fn report_url(value: &str) -> Result<tauri::Url, String> {
    if value.len() > 8192
        || value
            .chars()
            .any(|c| c.is_control() || c.is_whitespace() || c == '\\')
    {
        return Err("Invalid report source URL".into());
    }
    let parsed = tauri::Url::parse(value).map_err(|_| "Invalid report source URL")?;
    let host = parsed
        .host_str()
        .unwrap_or("")
        .trim_end_matches('.')
        .to_ascii_lowercase();
    let local = host == "localhost"
        || host.ends_with(".localhost")
        || host.ends_with(".local")
        || host.ends_with(".internal")
        || host.ends_with(".lan")
        || !host.contains('.')
        || host.starts_with('[')
        || host
            .parse::<std::net::Ipv4Addr>()
            .map(|ip| {
                ip.is_private()
                    || ip.is_loopback()
                    || ip.is_link_local()
                    || ip.is_unspecified()
                    || ip.is_multicast()
                    || ip.is_broadcast()
            })
            .unwrap_or(false);
    if !matches!(parsed.scheme(), "https" | "http")
        || host.is_empty()
        || local
        || !parsed.username().is_empty()
        || parsed.password().is_some()
        || parsed.port().is_some_and(|p| p != 80 && p != 443)
    {
        return Err("Only public HTTP(S) report sources can be opened".into());
    }
    Ok(parsed)
}

#[cfg(test)]
mod report_url_tests {
    use super::report_url;

    #[test]
    fn public_source_links_keep_the_observed_path_and_query() {
        let value = "https://www.bbc.com/news/article?at_medium=RSS&at_campaign=news";
        assert_eq!(report_url(value).unwrap().as_str(), value);
    }

    #[test]
    fn sources_cannot_open_local_files_commands_or_private_services() {
        for value in [
            "file:///C:/secret",
            "javascript:alert(1)",
            "http://127.1/",
            "http://10.0.0.1/",
            "https://localhost/",
            "http://[::1]/",
            "https://user:pass@example.com/",
            "https://example.com:9000",
            "https://example.com/\\evil",
            "https://example.com/\n",
        ] {
            assert!(report_url(value).is_err(), "Accepted {value}");
        }
    }
}

/// This opens a source only after a deliberate report-link click, never from a model action.
#[tauri::command]
fn open_report_url(url: String) -> Result<(), String> {
    let parsed = report_url(&url)?;
    #[cfg(target_os = "windows")]
    Command::new("rundll32.exe")
        .args(["url.dll,FileProtocolHandler", parsed.as_str()])
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|_| "Could not open the default browser")?;
    #[cfg(not(target_os = "windows"))]
    return Err("Report source opening is currently supported on Windows".into());
    Ok(())
}

#[tauri::command]
async fn show_reminder_overlay(
    app: tauri::AppHandle,
    state: State<'_, ReminderOverlayState>,
    reminder: ReminderPayload,
) -> Result<(), String> {
    let window = app
        .get_webview_window("status")
        .ok_or("Status window unavailable")?;
    // Show the readable card immediately without taking keyboard focus. The
    // main window being open must not turn an arrival into an unnoticed dot.
    resize_status(
        &app,
        true,
        true,
        false,
        false,
        false,
        false,
        false,
        false,
        true,
        false,
        &app.state::<StatusWindowState>(),
    )?;
    window.show().map_err(|error| error.to_string())?;
    // A failed resize/show must not leave a phantom pending popup that makes
    // the delivery consumer believe the update was successfully displayed.
    let previous = state
        .pending
        .lock()
        .map_err(|_| "Reminder state is unavailable")?
        .replace(reminder.clone());
    // Do not steal keyboard focus from the user's current application.
    if let Err(error) = window.emit("reminder-updated", &reminder) {
        let mut pending = state
            .pending
            .lock()
            .map_err(|_| "Reminder state is unavailable")?;
        if pending
            .as_ref()
            .is_some_and(|value| value.id == reminder.id)
        {
            *pending = previous;
        }
        return Err(error.to_string());
    }
    Ok(())
}

#[tauri::command]
fn pending_reminder(
    state: State<'_, ReminderOverlayState>,
) -> Result<Option<ReminderPayload>, String> {
    state
        .pending
        .lock()
        .map(|value| value.clone())
        .map_err(|_| "Reminder state is unavailable".to_string())
}

#[tauri::command]
fn close_reminder_overlay(
    app: tauri::AppHandle,
    state: State<'_, ReminderOverlayState>,
) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("reminder") {
        window.close().map_err(|error| error.to_string())?;
    }
    *state
        .pending
        .lock()
        .map_err(|_| "Reminder state is unavailable")? = None;
    if let Some(window) = app.get_webview_window("status") {
        window
            .emit("reminder-cleared", ())
            .map_err(|error| error.to_string())?;
    }
    Ok(())
}

/// The pointer came onto an open notification: the person means to read it. Arriving alerts
/// never take focus, but WebView2 gives an unfocused window no mouse wheel, so a long
/// notification could not be scrolled at all. Focus follows the person's own hand only.
#[tauri::command]
fn focus_status(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("status") {
        if !window.is_focused().unwrap_or(false) {
            let _ = window.set_focus();
        }
    }
}

#[tauri::command]
fn quit_mavo(app: tauri::AppHandle) {
    app.exit(0);
}

#[tauri::command]
fn show_main(app: tauri::AppHandle, activity: bool) -> Result<(), String> {
    let main = app
        .get_webview_window("main")
        .ok_or("Main window unavailable")?;
    main.show().map_err(|e| e.to_string())?;
    main.unminimize().map_err(|e| e.to_string())?;
    main.set_focus().map_err(|e| e.to_string())?;
    if activity {
        main.emit("mavo-open-activity", ())
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn status_expanded(
    app: tauri::AppHandle,
    expanded: bool,
    peek: Option<bool>,
    missed: Option<bool>,
    fan: Option<bool>,
    reader: Option<bool>,
    glance: Option<bool>,
    compose: Option<bool>,
    crown: Option<bool>,
    drive: Option<bool>,
    state: State<'_, StatusWindowState>,
    reminders: State<'_, ReminderOverlayState>,
) -> Result<(), String> {
    let has_message = reminders
        .pending
        .lock()
        .map_err(|_| "Reminder state unavailable")?
        .is_some();
    resize_status(
        &app,
        expanded,
        has_message,
        peek.unwrap_or(false),
        missed.unwrap_or(false),
        fan.unwrap_or(false),
        reader.unwrap_or(false),
        glance.unwrap_or(false),
        compose.unwrap_or(false),
        crown.unwrap_or(false),
        drive.unwrap_or(false),
        &state,
    )?;
    if compose.unwrap_or(false) {
        // Making an agent from the desktop is typing: the panel takes the keyboard (only when
        // the person opened it; arriving alerts still never take focus).
        if let Some(window) = app.get_webview_window("status") {
            let _ = window.set_focus();
        }
    }
    Ok(())
}

fn resize_status(
    app: &tauri::AppHandle,
    expanded: bool,
    has_message: bool,
    peek: bool,
    missed: bool,
    fan: bool,
    reader: bool,
    glance: bool,
    compose: bool,
    crown: bool,
    drive: bool,
    state: &StatusWindowState,
) -> Result<(), String> {
    let window = app
        .get_webview_window("status")
        .ok_or("Status window unavailable")?;
    let mut size = window.outer_size().map_err(|e| e.to_string())?;
    let mut position = window.outer_position().map_err(|e| e.to_string())?;
    let scale = window.scale_factor().map_err(|e| e.to_string())?;
    let mut anchor = state
        .anchor
        .lock()
        .map_err(|_| "Status position unavailable")?;
    if expanded && anchor.is_none() {
        *anchor = Some(position);
    }
    let mut reader_restore = state
        .reader_restore
        .lock()
        .map_err(|_| "Notification position unavailable")?;
    if expanded && has_message && reader {
        // Explicit reading mode fills this monitor's usable area, not other
        // monitors or the taskbar. Preserve the compact geometry for restore.
        let monitor = window
            .current_monitor()
            .map_err(|e| e.to_string())?
            .or(window.primary_monitor().map_err(|e| e.to_string())?)
            .ok_or("No display is available for the notification")?;
        reader_restore.get_or_insert((position, size));
        let area = *monitor.work_area();
        window.set_size(area.size).map_err(|e| e.to_string())?;
        window
            .set_position(area.position)
            .map_err(|e| e.to_string())?;
        // Focus only on explicit expansion so Escape works. Arriving alerts
        // still never steal focus from the person's current application.
        if let Err(error) = window.set_focus() {
            eprintln!("Could not focus notification reader: {error}");
        }
        return Ok(());
    }
    if let Some((previous_position, previous_size)) = *reader_restore {
        window.set_size(previous_size).map_err(|e| e.to_string())?;
        window
            .set_position(previous_position)
            .map_err(|e| e.to_string())?;
        position = previous_position;
        size = previous_size;
        *reader_restore = None;
    }
    if expanded && fan && !has_message {
        // The Crew spread over the whole screen (a hundred agents need the room): the window
        // covers the work area, above the taskbar; the page draws the icon where it was.
        if let Some(monitor) = window
            .current_monitor()
            .map_err(|e| e.to_string())?
            .or(window.primary_monitor().map_err(|e| e.to_string())?)
        {
            let area = *monitor.work_area();
            window.set_size(area.size).map_err(|e| e.to_string())?;
            window
                .set_position(area.position)
                .map_err(|e| e.to_string())?;
            return Ok(());
        }
    }
    // The pill and the glance are also Let me drive's (no message then): its bot with Read,
    // and the steps it recorded. It used to fall through to the menu's size.
    // An arriving alert is the crown: a wide, short bar at the top middle of the screen. A card
    // opened from it drops down from the same place; folding goes back to the icon.
    let mut crowned = state.crowned.lock().map_err(|_| "Alert position unavailable")?;
    let from_top = expanded && (crown || *crowned);
    *crowned = expanded && (crown || (*crowned && has_message));
    drop(crowned);
    let (width, height) = if expanded && crown {
        (CROWN_WIDTH, CROWN_HEIGHT)
    } else if expanded && compose {
        // Making an agent from the desktop: a short chat with Mavo, then its setup card.
        (380.0, 520.0)
    } else if expanded && drive {
        // Let me drive's card: one size from start to finish (the track, the clicks as they are
        // recorded, the steps to save), so it never jumps while the person uses the browser.
        (380.0, 320.0)
    } else if expanded && peek {
        (380.0, 72.0)
    } else if expanded && glance {
        // A routine update's glance: a line, its top item and the buttons.
        (380.0, 236.0)
    } else if expanded && has_message {
        (400.0, 380.0)
    } else if expanded && fan {
        // The Crew fanning out of the icon, a quarter circle up and to the left of it.
        (300.0, 300.0)
    } else if expanded && missed {
        // The updates that came while the laptop was closed, as a list.
        (320.0, 400.0)
    } else if expanded {
        (248.0, 336.0) // room for the Missed, Crew and Quit rows
    } else {
        (60.0, 60.0)
    };
    if !expanded {
        // Shrinking from the pill once left the page inside at the pill's size, drawing the
        // icon outside its window: a second, real resize makes the page follow.
        window
            .set_size(tauri::LogicalSize::new(width + 1.0, height + 1.0))
            .map_err(|e| e.to_string())?;
    }
    let desired = tauri::PhysicalSize::new(
        (width * scale).round() as u32,
        (height * scale).round() as u32,
    );
    let fitted = if let Some(monitor) = window
        .current_monitor()
        .map_err(|e| e.to_string())?
        .or(window.primary_monitor().map_err(|e| e.to_string())?)
    {
        fit_status_size(desired, *monitor.work_area(), (8.0 * scale).round() as u32)
    } else {
        desired
    };
    window
        .set_size(fitted)
        .map_err(|e| e.to_string())?;
    let actual = window.outer_size().map_err(|e| e.to_string())?;
    let area = window
        .current_monitor()
        .map_err(|e| e.to_string())?
        .or(window.primary_monitor().map_err(|e| e.to_string())?)
        .map(|monitor| *monitor.work_area());
    let target = if let (true, true, Some(area)) = (expanded, drive, area) {
        // Let me drive's bot sits in the bottom right corner of the screen, wherever the icon
        // is: under a top-middle icon it covered the browser's tabs and address bar (always on
        // top), so the person could not use the very window they were showing.
        bottom_right(area, actual, (12.0 * scale).round() as i32)
    } else if let (true, Some(area)) = (from_top, area) {
        top_middle(area, actual, (10.0 * scale).round() as i32)
    } else if expanded {
        // Grow away from the screen edges the icon sits by: up and left from the bottom right,
        // down and left under a top taskbar, up and right beside a left one.
        grow_from(position, size, actual, area)
    } else {
        anchor.take().unwrap_or(position)
    };
    window.set_position(target).map_err(|e| e.to_string())?;
    keep_status_visible(&window).map_err(|e| e.to_string())?;
    Ok(())
}

/// The crown's window: the bar, with room around it for its shadow and its drop-in.
const CROWN_WIDTH: f64 = 560.0;
const CROWN_HEIGHT: f64 = 92.0;

/// The bottom right corner of the work area (above a bottom taskbar).
fn bottom_right(
    area: tauri::PhysicalRect<i32, u32>,
    actual: tauri::PhysicalSize<u32>,
    margin: i32,
) -> tauri::PhysicalPosition<i32> {
    let right = area.position.x as i64 + area.size.width as i64;
    let bottom = area.position.y as i64 + area.size.height as i64;
    tauri::PhysicalPosition::new(
        (right - actual.width as i64 - margin as i64).max(area.position.x as i64) as i32,
        (bottom - actual.height as i64 - margin as i64).max(area.position.y as i64) as i32,
    )
}

/// Centred at the top of the work area (under a top taskbar, below it).
fn top_middle(
    area: tauri::PhysicalRect<i32, u32>,
    actual: tauri::PhysicalSize<u32>,
    margin: i32,
) -> tauri::PhysicalPosition<i32> {
    let spare = area.size.width as i64 - actual.width as i64;
    tauri::PhysicalPosition::new(
        (area.position.x as i64 + spare.max(0) / 2) as i32,
        area.position.y.saturating_add(margin),
    )
}

#[derive(Default)]
struct StatusWindowState {
    crowned: Mutex<bool>,
    anchor: Mutex<Option<tauri::PhysicalPosition<i32>>>,
    reader_restore: Mutex<Option<(tauri::PhysicalPosition<i32>, tauri::PhysicalSize<u32>)>>,
}

/// Which way a panel opens from the icon: toward the middle of the screen. True for an icon in
/// the right half (the panel opens to the left) and in the bottom half (it opens upward).
fn corner_of(
    position: tauri::PhysicalPosition<i32>,
    size: tauri::PhysicalSize<u32>,
    area: tauri::PhysicalRect<i32, u32>,
) -> (bool, bool) {
    let mid_x = position.x as i64 + size.width as i64 / 2;
    let mid_y = position.y as i64 + size.height as i64 / 2;
    (
        mid_x * 2 >= area.position.x as i64 * 2 + area.size.width as i64,
        mid_y * 2 >= area.position.y as i64 * 2 + area.size.height as i64,
    )
}

fn grow_from(
    position: tauri::PhysicalPosition<i32>,
    size: tauri::PhysicalSize<u32>,
    actual: tauri::PhysicalSize<u32>,
    area: Option<tauri::PhysicalRect<i32, u32>>,
) -> tauri::PhysicalPosition<i32> {
    let (right, bottom) = area.map_or((true, true), |area| corner_of(position, size, area));
    // An icon at the top middle (where it starts) opens straight down, centred under itself.
    let centred = area.is_some_and(|area| {
        let mid = position.x as i64 + size.width as i64 / 2;
        (mid - (area.position.x as i64 + area.size.width as i64 / 2)).abs() <= size.width as i64
    });
    tauri::PhysicalPosition::new(
        if centred {
            position.x + size.width as i32 / 2 - actual.width as i32 / 2
        } else if right {
            position.x + size.width as i32 - actual.width as i32
        } else {
            position.x
        },
        if bottom { position.y + size.height as i32 - actual.height as i32 } else { position.y },
    )
}

fn fit_status_position(
    position: tauri::PhysicalPosition<i32>,
    size: tauri::PhysicalSize<u32>,
    area: tauri::PhysicalRect<i32, u32>,
    margin: i32,
) -> tauri::PhysicalPosition<i32> {
    // A full-area reader must not be nudged eight pixels off screen by the
    // ordinary orb's safety margin when Windows emits resize/move events.
    let margin_x = if size.width >= area.size.width {
        0
    } else {
        margin
    };
    let margin_y = if size.height >= area.size.height {
        0
    } else {
        margin
    };
    let left = area.position.x.saturating_add(margin_x);
    let top = area.position.y.saturating_add(margin_y);
    let right =
        (area.position.x as i64 + area.size.width as i64 - size.width as i64 - margin_x as i64)
            .max(left as i64)
            .min(i32::MAX as i64) as i32;
    let bottom =
        (area.position.y as i64 + area.size.height as i64 - size.height as i64 - margin_y as i64)
            .max(top as i64)
            .min(i32::MAX as i64) as i32;
    tauri::PhysicalPosition::new(position.x.clamp(left, right), position.y.clamp(top, bottom))
}

fn keep_status_visible(window: &tauri::WebviewWindow) -> tauri::Result<()> {
    if let Some(monitor) = window.current_monitor()?.or(window.primary_monitor()?) {
        let position = window.outer_position()?;
        let size = window.outer_size()?;
        let fitted = fit_status_size(
            size,
            *monitor.work_area(),
            (8.0 * monitor.scale_factor()).round() as u32,
        );
        if fitted != size {
            window.set_size(fitted)?;
        }
        let bounded = fit_status_position(
            position,
            window.outer_size()?,
            *monitor.work_area(),
            (8.0 * monitor.scale_factor()).round() as i32,
        );
        if bounded != position {
            window.set_position(bounded)?;
        }
    }
    Ok(())
}

fn fit_status_size(
    size: tauri::PhysicalSize<u32>,
    area: tauri::PhysicalRect<i32, u32>,
    margin: u32,
) -> tauri::PhysicalSize<u32> {
    // The explicit full-area reader keeps its whole area. Ordinary popovers also
    // need their size bounded: clamping position alone cannot fit a large panel
    // on a small display or after a high-DPI monitor has been disconnected.
    let pad_x = if size.width == area.size.width { 0 } else { margin.saturating_mul(2) };
    let pad_y = if size.height == area.size.height { 0 } else { margin.saturating_mul(2) };
    tauri::PhysicalSize::new(
        size.width.max(1).min(area.size.width.saturating_sub(pad_x).max(1)),
        size.height.max(1).min(area.size.height.saturating_sub(pad_y).max(1)),
    )
}

#[cfg(test)]
mod status_position_tests {
    use super::{bottom_right, fit_status_position, fit_status_size, grow_from, top_middle};
    use tauri::{PhysicalPosition, PhysicalRect, PhysicalSize};

    fn rect(x: i32, y: i32, w: u32, h: u32) -> PhysicalRect<i32, u32> {
        PhysicalRect { position: PhysicalPosition::new(x, y), size: PhysicalSize::new(w, h) }
    }

    #[test]
    fn an_alert_opens_toward_the_middle_of_the_screen() {
        let area = rect(0, 0, 1920, 1040);
        let icon = PhysicalSize::new(60, 60);
        let card = PhysicalSize::new(400, 380);
        // Bottom right: up and to the left, its corner where the icon was.
        assert_eq!(grow_from(PhysicalPosition::new(1844, 964), icon, card, Some(area)), PhysicalPosition::new(1504, 644));
        // Top right (a top taskbar): down and to the left.
        assert_eq!(grow_from(PhysicalPosition::new(1844, 16), icon, card, Some(area)), PhysicalPosition::new(1504, 16));
        // Bottom left (a left taskbar): up and to the right.
        assert_eq!(grow_from(PhysicalPosition::new(16, 964), icon, card, Some(area)), PhysicalPosition::new(16, 644));
    }

    #[test]
    fn the_drive_bot_sits_in_the_bottom_right_corner_away_from_the_browser() {
        let area = tauri::PhysicalRect {
            position: tauri::PhysicalPosition::new(0, 0),
            size: tauri::PhysicalSize::new(1920, 1032),
        };
        let at = bottom_right(area, tauri::PhysicalSize::new(380, 236), 12);
        assert_eq!((at.x, at.y), (1920 - 380 - 12, 1032 - 236 - 12));
    }

    #[test]
    fn the_icon_at_the_top_middle_opens_its_menu_straight_down() {
        let area = rect(0, 0, 1920, 1040);
        let icon = PhysicalSize::new(60, 60);
        let at = top_middle(area, icon, 10);
        assert_eq!(at, PhysicalPosition::new(930, 10));
        assert_eq!(grow_from(at, icon, PhysicalSize::new(248, 336), Some(area)), PhysicalPosition::new(836, 10));
    }

    #[test]
    fn an_arriving_alert_sits_at_the_top_middle_like_a_crown() {
        let crown = PhysicalSize::new(560, 92);
        assert_eq!(top_middle(rect(0, 0, 1920, 1040), crown, 10), PhysicalPosition::new(680, 10));
        // Under a top taskbar, and on a second screen to the left.
        assert_eq!(top_middle(rect(0, 40, 1920, 1040), crown, 10), PhysicalPosition::new(680, 50));
        assert_eq!(top_middle(rect(-1280, 0, 1280, 984), crown, 10), PhysicalPosition::new(-920, 10));
    }

    #[test]
    fn popovers_fit_small_and_high_dpi_work_areas() {
        for scale in [1.0_f64, 1.25, 1.5, 2.0, 3.0] {
            let area = PhysicalRect { position: PhysicalPosition::new(-640, 0), size: PhysicalSize::new(640, 420) };
            let margin = (8.0 * scale).round() as u32;
            let fitted = fit_status_size(PhysicalSize::new((400.0 * scale) as u32, (380.0 * scale) as u32), area, margin);
            let at = fit_status_position(PhysicalPosition::new(0, 420), fitted, area, margin as i32);
            assert!(at.x >= area.position.x);
            assert!(at.y >= area.position.y);
            assert!(at.x + fitted.width as i32 <= 0);
            assert!(at.y + fitted.height as i32 <= 420);
            assert_eq!(fit_status_size(area.size, area, margin), area.size);
        }
    }

    #[test]
    fn full_area_reader_stays_inside_primary_and_negative_coordinate_monitors() {
        for position in [
            PhysicalPosition::new(0, 0),
            PhysicalPosition::new(-1920, -200),
        ] {
            let area = PhysicalRect {
                position,
                size: PhysicalSize::new(1920, 1040),
            };
            assert_eq!(
                fit_status_position(
                    PhysicalPosition::new(position.x + 8, position.y + 8),
                    area.size,
                    area,
                    8
                ),
                position
            );
        }
    }

    #[test]
    fn panel_fits_at_every_screen_edge_and_above_the_taskbar() {
        let area = PhysicalRect {
            position: PhysicalPosition::new(0, 0),
            size: PhysicalSize::new(1104, 680),
        };
        let size = PhysicalSize::new(310, 278); // 248 x 222 logical at 125% DPI.
        for x in [-4000, 0, 1094, 4000] {
            for y in [-4000, 0, 670, 4000] {
                let point = fit_status_position(PhysicalPosition::new(x, y), size, area, 10);
                assert!(point.x >= 10 && point.y >= 10);
                assert!(point.x + size.width as i32 <= 1094);
                assert!(point.y + size.height as i32 <= 670);
            }
        }
    }

    #[test]
    fn negative_monitor_coordinates_and_safe_dragged_positions_are_preserved() {
        let area = PhysicalRect {
            position: PhysicalPosition::new(-1920, 40),
            size: PhysicalSize::new(1920, 1040),
        };
        let size = PhysicalSize::new(372, 333); // 150% DPI.
        let inside = PhysicalPosition::new(-900, 200);
        assert_eq!(fit_status_position(inside, size, area, 12), inside);
        let outside = fit_status_position(PhysicalPosition::new(80, 1400), size, area, 12);
        assert!(outside.x + size.width as i32 <= -12);
        assert!(outside.y + size.height as i32 <= 1068);
    }
}

fn create_status_window(app: &tauri::AppHandle) -> tauri::Result<()> {
    let window = WebviewWindowBuilder::new(
        app,
        "status",
        WebviewUrl::App("index.html?overlay=status".into()),
    )
    .title("Mavo Status")
    .inner_size(60.0, 60.0)
    .resizable(false)
    .decorations(false)
    .transparent(true)
    .always_on_top(true)
    .skip_taskbar(true)
    .shadow(false)
    .visible(false)
    .build()?;
    // Windows can impose its initial minimum window width during creation.
    // Resize after creation, then dock using the actual physical window size.
    window.set_size(tauri::LogicalSize::new(60.0, 60.0))?;
    if let Some(monitor) = window.current_monitor()?.or(window.primary_monitor()?) {
        // The icon starts at the top middle of the screen (under a top taskbar, below it), where
        // an arriving alert opens as the crown. It can still be dragged anywhere.
        let scale = monitor.scale_factor();
        let actual = window.outer_size()?;
        window.set_position(top_middle(*monitor.work_area(), actual, (10.0 * scale).round() as i32))?;
    }
    keep_status_visible(&window)?;
    window.show()?;
    Ok(())
}

fn tray_icon(app: &tauri::AppHandle) -> tauri::Result<tauri::image::Image<'static>> {
    // Use the compiled app asset, not a separate hand-drawn bitmap of the old logo.
    let icon = app.default_window_icon().ok_or_else(|| {
        std::io::Error::new(std::io::ErrorKind::NotFound, "Mavo app icon is missing")
    })?;
    Ok(tauri::image::Image::new_owned(
        icon.rgba().to_vec(),
        icon.width(),
        icon.height(),
    ))
}

/// Mavo's icon for this theme: MAVO light on black when dark, dark on white when light.
fn themed_icon(theme: tauri::Theme) -> Option<tauri::image::Image<'static>> {
    let bytes: &'static [u8] = match theme {
        tauri::Theme::Light => include_bytes!("../icons/mavo-light.png"),
        _ => include_bytes!("../icons/mavo-dark.png"),
    };
    tauri::image::Image::from_bytes(bytes).ok()
}

/// The window and tray icons follow the theme, as the app inside does.
fn apply_theme_icon(app: &tauri::AppHandle, theme: tauri::Theme) {
    let Some(icon) = themed_icon(theme) else { return };
    for window in app.webview_windows().values() {
        let _ = window.set_icon(icon.clone());
    }
    if let Some(tray) = app.tray_by_id("mavo-status") {
        let _ = tray.set_icon(Some(icon));
    }
}

fn create_tray(app: &tauri::AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Mavo", true, None::<&str>)?;
    let desktop = MenuItem::with_id(app, "desktop", "Desktop button", true, None::<&str>)?;
    let pause = MenuItem::with_id(app, "pause", "Pause automations", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Mavo", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &desktop, &pause, &quit])?;
    TrayIconBuilder::with_id("mavo-status")
        .icon(tray_icon(app)?)
        .tooltip("Mavo is running")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => {
                let _ = show_main(app.clone(), false);
            }
            "desktop" => {
                if let Some(w) = app.get_webview_window("status") {
                    if w.is_visible().unwrap_or(false) {
                        let _ = w.hide();
                    } else {
                        let _ = w.show();
                    }
                }
            }
            "pause" => {
                let _ = app.emit("mavo-pause-all", ());
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if matches!(
                event,
                TrayIconEvent::Click {
                    button: MouseButton::Left,
                    button_state: MouseButtonState::Up,
                    ..
                }
            ) {
                let _ = show_main(tray.app_handle().clone(), false);
            }
        })
        .build(app)?;
    Ok(())
}

fn close_tools(state: &BackendState) {
    if let Ok(mut stream) = std::net::TcpStream::connect_timeout(
        &std::net::SocketAddr::from(([127, 0, 0, 1], state.port)),
        Duration::from_secs(1),
    ) {
        let _ = stream.set_read_timeout(Some(Duration::from_secs(4)));
        let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
        let request = format!("POST /api/v1/runtime/close-tools HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", state.token);
        if stream.write_all(request.as_bytes()).is_ok() {
            let mut buffer = [0u8; 1024];
            let _ = stream.read(&mut buffer);
        }
    }
}

fn available_port() -> Result<u16, String> {
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|listener| listener.local_addr())
        .map(|address| address.port())
        .map_err(|error| format!("Could not allocate a local port: {error}"))
}

fn random_token() -> String {
    let mut bytes = [0_u8; 32];
    OsRng.fill_bytes(&mut bytes);
    hex::encode(bytes)
}

fn development_backend() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("backend")
}

fn start_backend(app: &tauri::AppHandle) -> Result<BackendState, String> {
    let port = available_port()?;
    let token = random_token();
    let app_data = app
        .path()
        .app_local_data_dir()
        .map_err(|error| format!("Could not resolve app data: {error}"))?;
    fs::create_dir_all(app_data.join("logs"))
        .map_err(|error| format!("Could not create app data: {error}"))?;

    let configured = std::env::var_os("MAVO_BACKEND_EXECUTABLE").map(PathBuf::from);
    let packaged = if cfg!(debug_assertions) {
        None
    } else {
        app.path()
            .resource_dir()
            .ok()
            .map(|path| path.join("mavo-backend").join("mavo-backend.exe"))
            .filter(|path| path.exists())
    };
    let backend_root = development_backend();
    let executable = configured.or(packaged).unwrap_or_else(|| {
        backend_root
            .join(".venv")
            .join("Scripts")
            .join("python.exe")
    });

    if !executable.exists() {
        return Err(format!(
            "Backend executable was not found at {}. Run scripts/setup.ps1 first.",
            executable.display()
        ));
    }

    let log_path = app_data.join("logs").join("backend.log");
    let stdout = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map_err(|error| format!("Could not open backend log: {error}"))?;
    let stderr = stdout
        .try_clone()
        .map_err(|error| format!("Could not initialize backend logging: {error}"))?;

    let is_python = executable
        .file_stem()
        .and_then(|name| name.to_str())
        .is_some_and(|name| name.eq_ignore_ascii_case("python"));
    let mut command = Command::new(&executable);
    if is_python {
        command.args(["-m", "mavo.main"]);
        command.current_dir(&backend_root);
    }
    command
        .args(["--host", "127.0.0.1", "--port", &port.to_string()])
        .env("MAVO_API_TOKEN", &token)
        .env("MAVO_DATA_DIR", &app_data)
        // Local publisher supervision is a development convenience only. Release
        // apps use the configured hosted service and never carry its shared key.
        .env(
            "MAVO_DEV_MANAGE_CORE",
            if cfg!(debug_assertions) {
                "true"
            } else {
                "false"
            },
        )
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr));
    #[cfg(target_os = "windows")]
    command.creation_flags(CREATE_NO_WINDOW);
    let mut child = command
        .spawn()
        .map_err(|error| format!("Could not start the Mavo backend: {error}"))?;
    #[cfg(target_os = "windows")]
    let job = match BackendJob::attach(&child) {
        Ok(job) => job,
        Err(error) => {
            let _ = Command::new("taskkill.exe")
                .args(["/PID", &child.id().to_string(), "/T", "/F"])
                .creation_flags(CREATE_NO_WINDOW)
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
            let _ = child.kill();
            let _ = child.wait();
            return Err(error);
        }
    };

    Ok(BackendState {
        child: Mutex::new(Some(child)),
        port,
        token,
        #[cfg(target_os = "windows")]
        _job: job,
    })
}

pub fn run() {
    let application = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            backend_config,
            open_google_url,
            open_github_url,
            open_report_url,
            show_reminder_overlay,
            pending_reminder,
            close_reminder_overlay,
            show_main,
            status_expanded,
            focus_status,
            quit_mavo
        ])
        .setup(|app| {
            let state = start_backend(app.handle()).map_err(std::io::Error::other)?;
            app.manage(state);
            app.manage(ReminderOverlayState {
                pending: Mutex::new(None),
            });
            app.manage(StatusWindowState::default());
            create_tray(app.handle())?;
            create_status_window(app.handle())?;
            if let Some(main) = app.get_webview_window("main") {
                if let Ok(theme) = main.theme() {
                    apply_theme_icon(app.handle(), theme);
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::ThemeChanged(theme) = event {
                apply_theme_icon(window.app_handle(), *theme);
            }
            if window.label() == "status"
                && matches!(
                    event,
                    WindowEvent::Moved(_)
                        | WindowEvent::Resized(_)
                        | WindowEvent::ScaleFactorChanged { .. }
                )
            {
                if let Some(status) = window.app_handle().get_webview_window("status") {
                    if let Err(error) = keep_status_visible(&status) {
                        eprintln!("Could not keep Mavo status on screen: {error}");
                    }
                }
            }
            if window.label() == "main" {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    let _ = window.hide();
                    if let Some(status) = window.app_handle().get_webview_window("status") {
                        let _ = status.show();
                    }
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("failed to build Mavo");

    application.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            if let Some(state) = app_handle.try_state::<BackendState>() {
                close_tools(&state);
                if let Ok(mut child) = state.child.lock() {
                    if let Some(process) = child.as_mut() {
                        let _ = process.kill();
                        let _ = process.wait();
                    }
                    *child = None;
                }
            }
        }
    });
}
