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
// In:  {"cmd":"send","req","to","text"}  {"cmd":"check","req","phone"}
//      {"cmd":"logout","req"}  {"cmd":"stop"}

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

  sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      say({ type: "state", state: "qr", qr: await QRCode.toDataURL(qr, { margin: 1, width: 264 }) });
    }
    if (connection === "open") {
      attempts = 0;
      const me = sock.user || {};
      say({ type: "state", state: "open", me: { id: jidNormalizedUser(me.id || ""), name: me.name || me.notify || "" } });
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
    if (type !== "notify") return; // not history
    for (const m of messages) {
      const chat = m.key?.remoteJid || "";
      if (!chat || m.key.fromMe || chat === "status@broadcast" || chat.endsWith("@newsletter") || chat.endsWith("@broadcast")) continue;
      if (m.message?.protocolMessage || m.message?.reactionMessage) continue;
      const body = text(m.message);
      if (!body) continue;
      const group = !!isJidGroup(chat);
      const out = {
        type: "message",
        id: m.key.id,
        chat,
        chat_alt: m.key.remoteJidAlt || null,
        sender: group ? m.key.participant || "" : chat,
        name: m.pushName || "",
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
      const sent = await sock.sendMessage(jid, { text: String(cmd.text || "") });
      reply(true, { result: { id: sent?.key?.id || null, to: jid } });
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
