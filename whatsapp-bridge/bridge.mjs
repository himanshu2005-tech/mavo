// Mavo's WhatsApp link. Baileys pairs this computer as a linked device (like WhatsApp Web) and
// passes messages to Mavo's backend: one JSON object per line on stdout, commands on stdin.
// Logs go to stderr. Nothing here decides anything: the backend checks every send against the
// agent's permissions before it asks for one.
//
//   node bridge.mjs <auth folder>
//
// Out: {"type":"state","state":"starting|qr|open|closed|logged_out","qr"?,"me"?,"error"?}
//      {"type":"message","id","chat","sender","name","text","at","group","chat_name"?}
//      {"type":"reply","req","ok","result"?|"error"?}
//      (also "from_me": true for what the person sent, from any of their devices)
// In:  {"cmd":"send","req","to","text","quote"?}  {"cmd":"check","req","phone"}
//      {"cmd":"send_file","req","to","path","name","mime","caption"?}
//      {"cmd":"react","req","chat","id","from_me","participant"?,"emoji"}
//      {"cmd":"logout","req"}  {"cmd":"stop"}
// Saved contacts (names as saved on the phone, with numbers) and chat names are kept in
// <auth folder>/mavo-contacts.json, so Mavo can find "Mummy" by name.

import { readFileSync, writeFileSync, existsSync, renameSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import makeWASocket, {
  Browsers,
  DisconnectReason,
  fetchLatestBaileysVersion,
  isJidGroup,
  jidNormalizedUser,
  useMultiFileAuthState,
} from "@whiskeysockets/baileys";
import pino from "pino";
import QRCode from "qrcode";

const folder = process.argv[2];
if (!folder) {
  process.stderr.write("usage: node bridge.mjs <auth folder>\n");
  process.exit(2);
}

const logger = pino({ level: "warn" }, pino.destination(2));
const say = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");

let sock = null;
let stopping = false;
let attempts = 0;
const groupNames = new Map();

// The person's contacts and chats by id: {name (saved), notify (their own), phone, lid, chat}.
const book = join(folder, "mavo-contacts.json");
let people = {};
try {
  people = JSON.parse(readFileSync(book, "utf8")) || {};
} catch {
  people = {};
}
let saving = null;
function keep(list) {
  let changed = false;
  for (const c of list || []) {
    const id = c?.id;
    if (!id || id === "status@broadcast" || id.endsWith("@newsletter")) continue;
    const was = people[id] || {};
    const now = {
      ...was,
      ...(c.name ? { name: String(c.name).slice(0, 120) } : {}),
      ...(c.notify ? { notify: String(c.notify).slice(0, 120) } : {}),
      ...(c.verifiedName ? { notify: was.notify || String(c.verifiedName).slice(0, 120) } : {}),
      ...(c.subject ? { name: String(c.subject).slice(0, 120) } : {}),
      ...(c.phoneNumber ? { phone: String(c.phoneNumber) } : {}),
      ...(c.lid ? { lid: String(c.lid) } : {}),
    };
    if (id.endsWith("@s.whatsapp.net") && !now.phone) now.phone = id;
    if (JSON.stringify(now) !== JSON.stringify(was)) {
      people[id] = now;
      changed = true;
    }
  }
  if (changed && !saving) {
    saving = setTimeout(() => {
      saving = null;
      try {
        writeFileSync(book + ".tmp", JSON.stringify(people));
        renameSync(book + ".tmp", book);
      } catch (e) {
        logger.warn({ e: String(e) }, "contacts not saved");
      }
    }, 1500);
  }
}

function text(message) {
  const m = message || {};
  const inner = m.ephemeralMessage?.message || m.viewOnceMessage?.message || m.viewOnceMessageV2?.message;
  if (inner) return text(inner);
  return (
    m.conversation ||
    m.extendedTextMessage?.text ||
    m.imageMessage?.caption ||
    m.videoMessage?.caption ||
    m.documentMessage?.caption ||
    (m.imageMessage && "[photo]") ||
    (m.videoMessage && "[video]") ||
    (m.audioMessage && "[voice message]") ||
    (m.documentMessage && `[document: ${m.documentMessage.fileName || "file"}]`) ||
    (m.stickerMessage && "[sticker]") ||
    (m.locationMessage && "[location]") ||
    (m.contactMessage && `[contact: ${m.contactMessage.displayName || ""}]`) ||
    ""
  );
}

async function groupName(jid) {
  if (groupNames.has(jid)) return groupNames.get(jid);
  try {
    const meta = await sock.groupMetadata(jid);
    groupNames.set(jid, meta.subject || "");
  } catch {
    groupNames.set(jid, "");
  }
  return groupNames.get(jid);
}

async function connect() {
  const { state, saveCreds } = await useMultiFileAuthState(folder);
  let version;
  try {
    ({ version } = await fetchLatestBaileysVersion());
  } catch {
    version = undefined; // Baileys' own default
  }
  say({ type: "state", state: "starting" });
  sock = makeWASocket({
    auth: state,
    version,
    logger,
    browser: Browsers.windows("Mavo"),
    markOnlineOnConnect: false, // the phone keeps getting notifications
    syncFullHistory: false,
  });
  sock.ev.on("creds.update", saveCreds);
  sock.ev.on("contacts.upsert", keep);
  sock.ev.on("contacts.update", keep);
  sock.ev.on("messaging-history.set", ({ contacts, chats }) => {
    keep(contacts);
    keep((chats || []).map((c) => ({ id: c.id, subject: c.name })));
  });
  sock.ev.on("groups.upsert", (groups) => keep((groups || []).map((g) => ({ id: g.id, subject: g.subject }))));

  sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      say({ type: "state", state: "qr", qr: await QRCode.toDataURL(qr, { margin: 1, width: 264 }) });
    }
    if (connection === "open") {
      attempts = 0;
      const me = sock.user || {};
      say({ type: "state", state: "open", me: { id: jidNormalizedUser(me.id || ""), name: me.name || me.notify || "" } });
      if (!existsSync(book)) {
        // Linked before Mavo kept contacts: their saved names come once more, from the start of
        // the contacts collection (what linking itself does). Only that collection, only once.
        try {
          await state.keys.set({ "app-state-sync-version": { critical_unblock_low: null } });
          await sock.resyncAppState(["critical_unblock_low"], true);
        } catch (e) {
          logger.warn({ e: String(e) }, "contacts resync failed");
        }
        try {
          const groups = await sock.groupFetchAllParticipating();
          keep(Object.values(groups || {}).map((g) => ({ id: g.id, subject: g.subject })));
        } catch {
          // no groups, or not allowed: names still come with messages
        }
        if (!existsSync(book)) writeFileSync(book, JSON.stringify(people));
      }
    }
    if (connection === "close") {
      const code = lastDisconnect?.error?.output?.statusCode;
      if (code === DisconnectReason.loggedOut) {
        say({ type: "state", state: "logged_out", error: "WhatsApp unlinked this computer." });
        setTimeout(() => process.exit(0), 200); // the backend forgets the keys
        return;
      }
      if (stopping) return;
      attempts += 1;
      const wait = code === DisconnectReason.restartRequired ? 0 : Math.min(60000, 2000 * 2 ** Math.min(attempts, 5));
      say({ type: "state", state: "closed", error: lastDisconnect?.error?.message || "Connection closed" });
      setTimeout(() => connect().catch((e) => say({ type: "state", state: "closed", error: String(e?.message || e) })), wait);
    }
  });

  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    for (const m of messages) {
      const chat = m.key?.remoteJid || "";
      const mine = !!m.key?.fromMe;
      // What arrives is new mail ("notify"); what the person sent, from any device, is kept too.
      if (type !== "notify" && !(mine && type === "append")) continue;
      if (!chat || chat === "status@broadcast" || chat.endsWith("@newsletter") || chat.endsWith("@broadcast")) continue;
      if (m.message?.protocolMessage || m.message?.reactionMessage) continue;
      const body = text(m.message);
      if (!body) continue;
      const group = !!isJidGroup(chat);
      if (!mine && m.pushName) keep([{ id: group ? m.key.participant || "" : chat, notify: m.pushName }]);
      const out = {
        type: "message",
        id: m.key.id,
        chat,
        chat_alt: m.key.remoteJidAlt || null,
        sender: mine ? "me" : group ? m.key.participant || "" : chat,
        name: mine ? "You" : m.pushName || "",
        from_me: mine,
        text: body.slice(0, 8000),
        at: Number(m.messageTimestamp || 0) * 1000 || Date.now(),
        group,
      };
      if (group) out.chat_name = await groupName(chat);
      say(out);
    }
  });
}

async function jidFor(to) {
  const value = String(to || "").trim();
  if (value.includes("@")) return value;
  const digits = value.replace(/[^\d]/g, "");
  if (digits.length < 7) throw new Error("Give a phone number with its country code, like 919876543210.");
  const [found] = (await sock.onWhatsApp(digits)) || [];
  if (!found?.exists) throw new Error(`${value} isn't on WhatsApp.`);
  return found.jid;
}

async function handle(line) {
  let cmd;
  try {
    cmd = JSON.parse(line);
  } catch {
    return;
  }
  const reply = (ok, extra) => say({ type: "reply", req: cmd.req, ok, ...extra });
  try {
    if (cmd.cmd === "stop") {
      stopping = true;
      sock?.end(undefined);
      process.exit(0);
    }
    if (!sock) throw new Error("WhatsApp isn't connected yet.");
    if (cmd.cmd === "send") {
      const jid = await jidFor(cmd.to);
      const q = cmd.quote;
      const options = q?.id
        ? { quoted: { key: { remoteJid: jid, id: q.id, fromMe: !!q.from_me, participant: q.participant || undefined }, message: { conversation: String(q.text || "") } } }
        : undefined;
      const sent = await sock.sendMessage(jid, { text: String(cmd.text || "") }, options);
      reply(true, { result: { id: sent?.key?.id || null, to: jid } });
    } else if (cmd.cmd === "send_file") {
      const jid = await jidFor(cmd.to);
      const data = readFileSync(String(cmd.path));
      const mime = String(cmd.mime || "application/octet-stream");
      const caption = cmd.caption ? String(cmd.caption) : undefined;
      const content = mime.startsWith("image/")
        ? { image: data, mimetype: mime, caption }
        : mime.startsWith("video/")
          ? { video: data, mimetype: mime, caption }
          : { document: data, mimetype: mime, fileName: String(cmd.name || "file"), caption };
      const sent = await sock.sendMessage(jid, content);
      reply(true, { result: { id: sent?.key?.id || null, to: jid } });
    } else if (cmd.cmd === "react") {
      const key = { remoteJid: String(cmd.chat), id: String(cmd.id), fromMe: !!cmd.from_me, participant: cmd.participant || undefined };
      const sent = await sock.sendMessage(String(cmd.chat), { react: { text: String(cmd.emoji || ""), key } });
      reply(true, { result: { id: sent?.key?.id || null, to: cmd.chat } });
    } else if (cmd.cmd === "check") {
      reply(true, { result: { jid: await jidFor(cmd.phone) } });
    } else if (cmd.cmd === "logout") {
      stopping = true;
      try {
        await sock.logout();
      } catch {
        // already gone on the phone's side
      }
      reply(true, {});
      setTimeout(() => process.exit(0), 200);
    } else {
      reply(false, { error: "Unknown command" });
    }
  } catch (e) {
    reply(false, { error: String(e?.message || e) });
  }
}

createInterface({ input: process.stdin }).on("line", (line) => void handle(line));
process.stdin.on("end", () => {
  stopping = true; // the backend went away
  try {
    sock?.end(undefined);
  } catch {
    // ignore
  }
  process.exit(0);
});

connect().catch((e) => {
  say({ type: "state", state: "closed", error: String(e?.message || e) });
  process.exit(1);
});
