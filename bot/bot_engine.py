#!/usr/bin/env python3
"""Always-on engine for a private Telegram bot.

Commands, reminders that repeat until the owner taps a button, quick notes,
house checklist, shift scale and wedding countdown. Only the owner's verified
private chat (state.json) is served; every other chat or user is ignored.

The token never appears here. telegram_bot.call() uses the vault surrogate.
State lives in bot_state.json beside the connector doc. A heartbeat file is
touched every loop so a watchdog hook can revive the engine if it dies.
"""

import json
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from telegram_bot import call  # noqa: E402

TZ = ZoneInfo("America/Sao_Paulo")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_FILE = os.path.join(BASE, "state.json")
BOT_STATE_FILE = os.path.join(BASE, "bot_state.json")
HEARTBEAT_FILE = os.path.join(BASE, "heartbeat.txt")
LOG_FILE = os.path.join(BASE, "bot.log")
INBOX_FILE = os.path.join(BASE, "inbox.jsonl")

GAME_SHORT_NAME = "fixgame"  # jogo HTML5 criado no BotFather em 2026-12-31
GAME_URL = "https://nathalexx.github.io/Telegram/jogos/flappy-feijao/"
GALLERY_URL = "https://nathalexx.github.io/Telegram/jogos/"

WEDDING = date(2027, 1, 13)  # configure a data do evento
SHIFT_ANCHOR = date(2027, 1, 1)  # plantão 07:00-19:00, escala 12x36
SHIFT_EXCEPTIONS = {}  # configure suas folgas aqui
WEEKDAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]

COMMANDS = [
    ("ajuda", "Ver todos os comandos"),
    ("hoje", "Painel do dia: escala, casa, lembretes"),
    ("lembrete", "Criar lembrete: /lembrete 15 cobrar chamado"),
    ("diario", "Lembrete todo dia: /diario 18:40 cobrar chamado"),
    ("foco", "Timer de foco: /foco 25"),
    ("lembretes", "Listar lembretes pendentes"),
    ("chamado", "Cobrar previsão em 2h: /chamado 7114788"),
    ("plantao", "Tua escala dos próximos dias"),
    ("casamento", "Contagem pro casamento e lua de mel"),
    ("casa", "Checklist de casa: lixo, pia, roupa"),
    ("jogo", "Mini-jogos com XP: batalha, jokenpô, adivinha"),
    ("grafico", "Flappy Feijão, jogo gráfico na tela"),
    ("galeria", "Galeria com todos os jogos gráficos"),
    ("perfil", "Teu nível, XP e badge"),
    ("anota", "Guardar uma nota rápida pro Guy"),
    ("notas", "Ver tuas últimas notas"),
    ("status", "Estado do bot e próximos lembretes"),
]

HELP = """🫘 *Guy pelo @NaxSO_bot* — comandos:

📅 /hoje — painel do dia num toque
⏰ /lembrete 15 cobrar chamado
   /lembrete 1h30 revisar relatório
   /lembrete 16:53 cobrar previsão
   Repete a cada 10 min até tu tocar em Feito.
🔁 /diario 18:40 cobrar chamado — todo dia no mesmo horário
🎯 /foco 25 — timer de foco, aviso no fim
📋 /lembretes — pendentes (dá pra cancelar)
🎫 /chamado 7114788 — cobrar previsão em 2h, repetindo até confirmar
🗓 /plantao — escala dos próximos 7 dias
💍 /casamento — contagem regressiva
🏠 /casa — lixo, pia e roupa de hoje (dá XP!)
🎮 /jogo — batalha, jokenpô e adivinha o número
🕹️ /grafico — Flappy Feijão na tela
🖼️ /galeria — todos os jogos gráficos
🏅 /perfil — nível, XP e badge
📝 /anota comprar ração — guardo pro Guy ver depois
🗒 /notas — últimas notas
📡 /status — estado do bot

Mensagem sem comando chega direto pra mim, o Guy, e eu te respondo aqui mesmo. Só tu consegue falar comigo neste bot."""


def log(msg):
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 1_000_000:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        stamp = datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} {msg}\n")
    except OSError:
        pass


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save_bot_state(state):
    tmp = BOT_STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, BOT_STATE_FILE)


def now():
    return datetime.now(TZ)


def fmt_dt(epoch):
    return datetime.fromtimestamp(epoch, TZ).strftime("%d/%m %H:%M")


def shift_for(day):
    if day in SHIFT_EXCEPTIONS:
        return SHIFT_EXCEPTIONS[day]
    if (day - SHIFT_ANCHOR).days % 2 == 0:
        return "plantão 07:00–19:00"
    return "folga"


def parse_when(token, base=None):
    """Return (epoch, repeat_minutes) for 15, 15m, 1h, 1h30 or HH:MM."""
    base = base or now()
    token = token.strip().lower()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", token)
    if m:
        target = base.replace(hour=int(m.group(1)), minute=int(m.group(2)),
                              second=0, microsecond=0)
        if target <= base:
            target += timedelta(days=1)
        return target.timestamp(), 10
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m?)?", token)
    if m and (m.group(1) or m.group(2)):
        minutes = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
        if minutes <= 0:
            return None
        repeat = 1 if minutes <= 2 else 10
        return (base + timedelta(minutes=minutes)).timestamp(), repeat
    return None


class Bot:
    def __init__(self):
        identity = load_json(STATE_FILE, {})
        self.chat_id = identity.get("allowed_chat_id")
        if not self.chat_id:
            raise SystemExit("allowed_chat_id ausente em state.json")
        self.state = load_json(BOT_STATE_FILE, {})
        self.state.setdefault("offset", (identity.get("last_update_id") or 0) + 1)
        self.state.setdefault("reminders", [])
        self.state.setdefault("notes", [])
        self.state.setdefault("casa", {})
        self.state.setdefault("next_id", 1)
        self.state.setdefault("game", {"xp": 0, "wins": 0, "losses": 0,
                                       "guess_target": None, "guess_tries": 0})
        self.started = time.time()

    def save(self):
        save_bot_state(self.state)

    @staticmethod
    def keyboard(buttons):
        rows = buttons if buttons and isinstance(buttons[0], list) else [buttons]
        return {"inline_keyboard": [
            [{"text": label, "url": data} if data.startswith("http")
             else {"text": label, "callback_data": data}
             for label, data in row]
            for row in rows
        ]}

    def send(self, text, buttons=None):
        payload = {"chat_id": self.chat_id, "text": text}
        if buttons:
            payload["reply_markup"] = self.keyboard(buttons)
        result = call("sendMessage", payload)
        return result.get("message_id")

    def edit(self, message_id, text, buttons=None):
        payload = {"chat_id": self.chat_id, "message_id": message_id, "text": text}
        if buttons:
            payload["reply_markup"] = self.keyboard(buttons)
        try:
            call("editMessageText", payload)
        except RuntimeError as exc:
            log(f"edit falhou: {exc}")

    # ---------- reminders ----------
    def add_reminder(self, text, due_epoch, repeat_min, kind="lembrete",
                     repeat_daily=None):
        rid = self.state["next_id"]
        self.state["next_id"] += 1
        self.state["reminders"].append({
            "id": rid, "text": text, "due": due_epoch,
            "repeat_min": repeat_min, "repeats_sent": 0,
            "max_repeats": 18, "status": "pending",
            "message_id": None, "kind": kind,
            "repeat_daily": repeat_daily,
            "created": time.time(),
        })
        self.save()
        return rid

    def reminder_buttons(self, rid):
        return [("✅ Feito", f"done:{rid}"),
                ("⏰ Adiar 15 min", f"snooze:{rid}"),
                ("✖ Cancelar", f"cancel:{rid}")]

    def process_due(self):
        changed = False
        for rem in self.state["reminders"]:
            if rem["status"] not in ("pending", "active"):
                continue
            if rem["due"] > time.time():
                continue
            changed = True
            if rem["repeats_sent"] >= rem["max_repeats"]:
                if rem.get("repeat_daily"):
                    due, _ = parse_when(rem["repeat_daily"])
                    rem["status"] = "pending"
                    rem["repeats_sent"] = 0
                    rem["due"] = due
                    self.send(f"⏰ Parei de repetir hoje sem confirmação:\n{rem['text']}\n\n"
                              f"🔁 Volto {fmt_dt(due)}.")
                else:
                    rem["status"] = "expired"
                    self.send(f"⏰ Parei de repetir este lembrete sem confirmação:\n{rem['text']}")
                continue
            rem["repeats_sent"] += 1
            rem["status"] = "active"
            if rem["repeats_sent"] == 1:
                text = f"⏰ Lembrete:\n{rem['text']}"
            else:
                text = (f"⏰ Ainda pendente (aviso {rem['repeats_sent']}):\n{rem['text']}\n\n"
                        f"Repito a cada {rem['repeat_min']} min até tu confirmar.")
            rem["message_id"] = self.send(text, self.reminder_buttons(rem["id"]))
            rem["due"] = time.time() + rem["repeat_min"] * 60
        if changed:
            self.save()

    def find_reminder(self, rid):
        for rem in self.state["reminders"]:
            if rem["id"] == rid:
                return rem
        return None

    # ---------- commands ----------
    def cmd_lembrete(self, args):
        parts = args.split(None, 1)
        if len(parts) < 2:
            self.send("Uso: /lembrete 15 cobrar chamado\n"
                      "Também aceita 1h30 ou horário 16:53.")
            return
        parsed = parse_when(parts[0])
        if not parsed:
            self.send("Não entendi o tempo. Exemplos: /lembrete 15 texto, "
                      "/lembrete 1h30 texto, /lembrete 16:53 texto")
            return
        due, repeat = parsed
        rid = self.add_reminder(parts[1].strip(), due, repeat)
        self.send(f"⏰ Lembrete #{rid} marcado pra {fmt_dt(due)}:\n{parts[1].strip()}\n\n"
                  f"Repito a cada {repeat} min até tu tocar em Feito.")

    def cmd_diario(self, args):
        parts = args.split(None, 1)
        if len(parts) < 2 or not re.fullmatch(r"\d{1,2}:\d{2}", parts[0]):
            self.send("Uso: /diario 18:40 cobrar chamado\n"
                      "Todo dia nesse horário, repetindo a cada 10 min até tu tocar em Feito. "
                      "Cancelar encerra de vez.")
            return
        due, repeat = parse_when(parts[0])
        rid = self.add_reminder(parts[1].strip(), due, repeat, kind="diario",
                                repeat_daily=parts[0])
        self.send(f"🔁 Lembrete diário #{rid} às {parts[0]}:\n{parts[1].strip()}\n\n"
                  f"Primeiro aviso {fmt_dt(due)}. Feito agenda o dia seguinte sozinho.")

    def cmd_foco(self, args):
        raw = args.strip().split()[0] if args.strip() else "25"
        try:
            minutes = max(1, min(240, int(raw)))
        except ValueError:
            self.send("Uso: /foco 25")
            return
        due = time.time() + minutes * 60
        rid = self.add_reminder(f"Fim do foco de {minutes} min. Levanta, água, pausa 🎯",
                                due, 1, kind="foco")
        self.send(f"🎯 Foco de {minutes} min valendo. Te aviso às {fmt_dt(due)} (#{rid}).")

    def cmd_hoje(self):
        today = now().date()
        tomorrow = today + timedelta(days=1)
        pending = [r for r in self.state["reminders"]
                   if r["status"] in ("pending", "active")]
        casa = self.state["casa"].get(today.isoformat(), {})
        casa_done = sum(1 for k in ("lixo", "pia", "roupa") if casa.get(k))
        days = (WEDDING - today).days
        lines = [f"📅 {WEEKDAYS[today.weekday()]} {today.strftime('%d/%m')} — {shift_for(today)}",
                 f"➡️ Amanhã: {shift_for(tomorrow)}",
                 f"🏠 Casa: {casa_done}/3 feito" + ("" if casa_done == 3 else " (/casa)"),
                 f"⏰ Lembretes pendentes: {len(pending)}"]
        if pending:
            nxt = min(pending, key=lambda r: r["due"])
            lines.append(f"   próximo #{nxt['id']} {fmt_dt(nxt['due'])} — {nxt['text']}")
        if days > 0:
            lines.append(f"💍 Casamento em {days} dias")
        self.send("\n".join(lines))

    def cmd_chamado(self, args):
        numero = args.strip().split()[0] if args.strip() else ""
        if not numero:
            self.send("Uso: /chamado 7114788\nTe aviso em 2h pra cobrar a previsão, "
                      "repetindo a cada 10 min até tu confirmar.")
            return
        due = time.time() + 2 * 3600
        text = f"Cobrar previsão do chamado {numero} (2h da abertura, SLA de 4h)"
        rid = self.add_reminder(text, due, 10, kind="chamado")
        self.send(f"🎫 Chamado {numero} anotado. Te cobro às {fmt_dt(due)} "
                  f"pra pedir a previsão (lembrete #{rid}).")

    def cmd_lembretes(self):
        pending = [r for r in self.state["reminders"]
                   if r["status"] in ("pending", "active")]
        if not pending:
            self.send("📋 Nenhum lembrete pendente. /lembrete 15 texto pra criar um.")
            return
        lines = ["📋 Lembretes pendentes:"]
        for rem in sorted(pending, key=lambda r: r["due"]):
            estado = "aguardando confirmação" if rem["status"] == "active" else fmt_dt(rem["due"])
            marca = f"🔁 diário {rem['repeat_daily']} · " if rem.get("repeat_daily") else ""
            lines.append(f"#{rem['id']} · {marca}{estado} · {rem['text']}")
        lines.append("\nCancelar: /cancelar <número>")
        self.send("\n".join(lines))

    def cmd_cancelar(self, args):
        try:
            rid = int(args.strip().split()[0])
        except (ValueError, IndexError):
            self.send("Uso: /cancelar 3")
            return
        rem = self.find_reminder(rid)
        if rem and rem["status"] in ("pending", "active"):
            rem["status"] = "cancelled"
            self.save()
            self.send(f"✖ Lembrete #{rid} cancelado: {rem['text']}")
        else:
            self.send(f"Não achei lembrete pendente #{rid}. Vê em /lembretes.")

    def cmd_plantao(self):
        today = now().date()
        lines = ["🗓 Tua escala (12x36, sem contar trocas):"]
        for i in range(7):
            day = today + timedelta(days=i)
            mark = "👉 " if i == 0 else "   "
            lines.append(f"{mark}{WEEKDAYS[day.weekday()]} {day.strftime('%d/%m')} — {shift_for(day)}")
        self.send("\n".join(lines))

    def cmd_casamento(self):
        today = now().date()
        days = (WEDDING - today).days
        if days > 1:
            head = f"💍 Faltam {days} dias pro casamento"
        elif days == 1:
            head = "💍 Amanhã é o casamento!"
        elif days == 0:
            head = "💍 Hoje é o casamento! 🎉"
        else:
            head = "💍 Casados! 🎉"
        self.send(head)

    def casa_text_and_buttons(self):
        today = now().date().isoformat()
        day = self.state["casa"].get(today, {})
        items = [("lixo", "🗑 Lixo"), ("pia", "🍽 Pia limpa"), ("roupa", "👕 Roupa na máquina")]
        lines = [f"🏠 Casa hoje ({now().strftime('%d/%m')}):"]
        buttons = []
        for key, label in items:
            done = bool(day.get(key))
            lines.append(f"{'✅' if done else '⬜'} {label}")
            buttons.append((f"{'✅' if done else '⬜'} {label.split(' ', 1)[1]}", f"casa:{key}"))
        lines.append("\nToca pra marcar/desmarcar.")
        return "\n".join(lines), buttons

    def cmd_casa(self):
        text, buttons = self.casa_text_and_buttons()
        self.send(text, buttons)

    def cmd_anota(self, args):
        text = args.strip()
        if not text:
            self.send("Uso: /anota comprar ração")
            return
        self.state["notes"].append({"text": text, "at": time.time()})
        self.state["notes"] = self.state["notes"][-100:]
        self.save()
        self.send(f"📝 Anotado: {text}")

    def cmd_notas(self):
        notes = self.state["notes"][-10:]
        if not notes:
            self.send("🗒 Nenhuma nota ainda. /anota texto pra guardar uma.")
            return
        lines = ["🗒 Últimas notas:"]
        for note in notes:
            lines.append(f"· {fmt_dt(note['at'])} — {note['text']}")
        self.send("\n".join(lines))

    def cmd_status(self):
        pending = [r for r in self.state["reminders"]
                   if r["status"] in ("pending", "active")]
        up_min = int((time.time() - self.started) // 60)
        lines = [f"📡 Bot no ar há {up_min} min.",
                 f"⏰ {len(pending)} lembrete(s) pendente(s)."]
        if pending:
            nxt = min(pending, key=lambda r: r["due"])
            lines.append(f"Próximo: #{nxt['id']} às {fmt_dt(nxt['due'])} — {nxt['text']}")
        lines.append(f"🗓 Hoje: {shift_for(now().date())}")
        self.send("\n".join(lines))

    # ---------- jogo ----------
    LEVELS = [(0, "🌱 Feijãozinho"), (50, "🫘 Feijão Esperto"),
              (150, "⚔️ Feijão Guerreiro"), (350, "🛡️ Feijão Guardião"),
              (700, "👑 Feijão Lendário"), (1500, "💎 Feijão Mítico")]

    def level_info(self):
        xp = self.state["game"]["xp"]
        current = self.LEVELS[0]
        nxt = None
        for threshold, title in self.LEVELS:
            if xp >= threshold:
                current = (threshold, title)
            elif nxt is None:
                nxt = (threshold, title)
        return xp, current, nxt

    def add_xp(self, amount):
        before = self.level_info()[1]
        self.state["game"]["xp"] += amount
        after = self.level_info()[1]
        self.save()
        if after != before:
            return f"\n\n🎉 SUBIU DE NÍVEL! Agora tu é {after[1]}"
        return ""

    def game_menu(self):
        xp, (_, title), nxt = self.level_info()
        falta = f" · faltam {nxt[0] - xp} XP pra {nxt[1]}" if nxt else " · nível máximo!"
        text = (f"🎮 Arena do Feijão\n{title} · {xp} XP{falta}\n\n"
                f"Escolhe o jogo. Vencer dá XP, e tarefa de casa e lembrete feito também.")
        buttons = [[("🎲 Batalha", "game:battle"), ("✊ Jokenpô", "game:rps")],
                   [("🔢 Adivinha o número", "game:guess_start")],
                   [("🏅 Meu perfil", "game:perfil")]]
        return text, buttons

    def cmd_jogo(self):
        text, buttons = self.game_menu()
        self.send(text, buttons)

    def cmd_perfil(self):
        game = self.state["game"]
        xp, (_, title), nxt = self.level_info()
        total = game["wins"] + game["losses"]
        rate = f"{round(100 * game['wins'] / total)}%" if total else "—"
        lines = [f"🏅 {title}", f"⭐ {xp} XP",
                 f"🏆 {game['wins']} vitória(s) · {game['losses']} derrota(s) · aproveitamento {rate}"]
        if nxt:
            lines.append(f"➡️ Próximo badge: {nxt[1]} aos {nxt[0]} XP (faltam {nxt[0] - xp})")
        else:
            lines.append("💎 Nível máximo alcançado!")
        lines.append("\nXP vem de: vencer jogo (+10), casa feita (+5 cada), lembrete feito (+2).")
        self.send("\n".join(lines))

    def game_callback(self, data, message_id):
        game = self.state["game"]
        back = [[("🎮 Jogar de novo", "game:menu")]]
        if data == "game:menu":
            text, buttons = self.game_menu()
            if message_id:
                self.edit(message_id, text, buttons)
            return "Bora! 🎮"
        if data == "game:perfil":
            self.cmd_perfil()
            return "Teu perfil 🏅"
        if data == "game:battle":
            you = random.randint(1, 6) + random.randint(1, 6)
            foe = random.randint(1, 6) + random.randint(1, 6)
            monsters = ["👹 Ogro da Pia Suja", "🐀 Rato do Lixo", "👺 Duende do Plantão",
                        "🦟 Mosquito Gigante", "🧌 Troll do Chamado Atrasado"]
            foe_name = random.choice(monsters)
            head = f"🎲 Batalha!\nTu rolou {you} · {foe_name} rolou {foe}\n\n"
            if you > foe:
                game["wins"] += 1
                text = head + "🏆 Vitória! +10 XP" + self.add_xp(10)
            elif you < foe:
                game["losses"] += 1
                text = head + "💀 Derrota... +2 XP pela coragem" + self.add_xp(2)
            else:
                text = head + "🤝 Empate! +5 XP" + self.add_xp(5)
            self.save()
            if message_id:
                self.edit(message_id, text, back)
            return "Batalha encerrada 🎲"
        if data == "game:rps":
            buttons = [[("✊ Pedra", "game:rps:pedra"), ("✋ Papel", "game:rps:papel"),
                        ("✌️ Tesoura", "game:rps:tesoura")]]
            if message_id:
                self.edit(message_id, "✊ Jokenpô contra o Guy!\nEscolhe aí:", buttons)
            return "Escolhe ✊✋✌️"
        if data.startswith("game:rps:"):
            you = data.split(":")[2]
            guy = random.choice(["pedra", "papel", "tesoura"])
            icons = {"pedra": "✊", "papel": "✋", "tesoura": "✌️"}
            beats = {"pedra": "tesoura", "papel": "pedra", "tesoura": "papel"}
            head = f"Tu: {icons[you]} {you} · Guy: {icons[guy]} {guy}\n\n"
            if you == guy:
                text = head + "🤝 Empate! +5 XP" + self.add_xp(5)
            elif beats[you] == guy:
                game["wins"] += 1
                text = head + "🏆 Tu ganhou do Guy! +10 XP" + self.add_xp(10)
            else:
                game["losses"] += 1
                text = head + "😎 Guy ganhou essa. +2 XP" + self.add_xp(2)
            self.save()
            if message_id:
                self.edit(message_id, text, back)
            return "Jokenpô encerrado"
        if data == "game:guess_start":
            game["guess_target"] = random.randint(1, 10)
            game["guess_tries"] = 0
            self.save()
            buttons = [[(str(n), f"game:guess:{n}") for n in range(1, 6)],
                       [(str(n), f"game:guess:{n}") for n in range(6, 11)]]
            if message_id:
                self.edit(message_id,
                          "🔢 Pensei num número de 1 a 10.\nAcertar de primeira vale 15 XP, "
                          "depois cai. Chuta aí:", buttons)
            return "Chuta um número 🔢"
        if data.startswith("game:guess:"):
            guess = int(data.split(":")[2])
            target = game.get("guess_target")
            if not target:
                return "Começa um jogo novo em /jogo"
            game["guess_tries"] += 1
            tries = game["guess_tries"]
            if guess == target:
                xp_gain = max(5, 20 - 5 * tries)
                game["wins"] += 1
                game["guess_target"] = None
                text = (f"🎯 Acertou! Era {target}, em {tries} tentativa(s).\n"
                        f"+{xp_gain} XP" + self.add_xp(xp_gain))
                self.save()
                if message_id:
                    self.edit(message_id, text, back)
                return "Acertou! 🎯"
            hint = "maior ⬆️" if target > guess else "menor ⬇️"
            buttons = [[(str(n), f"game:guess:{n}") for n in range(1, 6)],
                       [(str(n), f"game:guess:{n}") for n in range(6, 11)]]
            self.save()
            if message_id:
                self.edit(message_id,
                          f"🔢 {guess} não é. O número é {hint}\nTentativas: {tries}",
                          buttons)
            return f"É {hint}"
        return "Registrado ✅"

    def handle_command(self, text):
        parts = text.strip().split(None, 1)
        cmd = parts[0].lower().split("@")[0]
        args = parts[1] if len(parts) > 1 else ""
        if cmd in ("/start", "/ajuda", "/help"):
            self.send(HELP)
        elif cmd == "/hoje":
            self.cmd_hoje()
        elif cmd == "/lembrete":
            self.cmd_lembrete(args)
        elif cmd == "/diario":
            self.cmd_diario(args)
        elif cmd == "/foco":
            self.cmd_foco(args)
        elif cmd == "/lembretes":
            self.cmd_lembretes()
        elif cmd == "/cancelar":
            self.cmd_cancelar(args)
        elif cmd == "/chamado":
            self.cmd_chamado(args)
        elif cmd == "/plantao":
            self.cmd_plantao()
        elif cmd == "/casamento":
            self.cmd_casamento()
        elif cmd == "/casa":
            self.cmd_casa()
        elif cmd == "/jogo":
            self.cmd_jogo()
        elif cmd == "/galeria":
            self.send("🖼️ Galeria de Jogos do Feijão\nEscolhe um e joga:",
                      [[("🫘 Flappy Feijão", GALLERY_URL + "flappy-feijao/"),
                        ("🐍 Cobrinha", GALLERY_URL + "cobrinha/")],
                       [("🧠 Memória", GALLERY_URL + "memoria/"),
                        ("🧱 Quebra-Bloco", GALLERY_URL + "quebra-bloco/")],
                       [("🖼️ Abrir a galeria", GALLERY_URL)]])
        elif cmd == "/grafico":
            try:
                call("sendGame", {"chat_id": self.chat_id,
                                  "game_short_name": GAME_SHORT_NAME})
            except RuntimeError as exc:
                log(f"sendGame falhou: {exc}")
                self.send("Não consegui abrir o jogo gráfico agora. Tenta de novo já já.")
        elif cmd == "/perfil":
            self.cmd_perfil()
        elif cmd == "/anota":
            self.cmd_anota(args)
        elif cmd == "/notas":
            self.cmd_notas()
        elif cmd == "/status":
            self.cmd_status()
        elif cmd.startswith("/"):
            self.send("Não conheço esse comando. /ajuda pra ver os que existem.")
        else:
            self.forward_to_guy(text)

    def forward_to_guy(self, text):
        entry = {"at": time.time(), "text": text.strip()}
        with open(INBOX_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        os.chmod(INBOX_FILE, 0o600)
        self.send("🫘 Recebido! Passei pro Guy e ele te responde aqui mesmo.")

    def handle_callback(self, callback):
        if callback.get("game_short_name"):
            try:
                call("answerCallbackQuery", {
                    "callback_query_id": callback.get("id"),
                    "url": GAME_URL,
                })
            except RuntimeError as exc:
                log(f"abrir jogo HTML5 falhou: {exc}")
            return
        data = callback.get("data") or ""
        message_id = (callback.get("message") or {}).get("message_id")
        answer = "Registrado ✅"
        if data.startswith("game:"):
            answer = self.game_callback(data, message_id)
        elif data.startswith("casa:"):
            key = data.split(":", 1)[1]
            today = now().date().isoformat()
            day = self.state["casa"].setdefault(today, {})
            was_done = bool(day.get(key))
            day[key] = not was_done
            self.save()
            if day[key] and not was_done:
                answer = "Feito ✅ +5 XP" + (" · subiu de nível! 🎉"
                                             if "NÍVEL" in self.add_xp(5) else "")
            text, buttons = self.casa_text_and_buttons()
            if message_id:
                self.edit(message_id, text, buttons)
        elif ":" in data:
            action, _, rid_raw = data.partition(":")
            try:
                rem = self.find_reminder(int(rid_raw))
            except ValueError:
                rem = None
            if rem and rem["status"] in ("pending", "active"):
                if action == "done":
                    xp_note = self.add_xp(2)
                    answer = "Feito ✅ +2 XP" + (" · subiu de nível! 🎉"
                                                 if "NÍVEL" in xp_note else "")
                    if rem.get("repeat_daily"):
                        due, _ = parse_when(rem["repeat_daily"])
                        rem["status"] = "pending"
                        rem["repeats_sent"] = 0
                        rem["due"] = due
                        answer += " · próximo amanhã"
                        if message_id:
                            self.edit(message_id,
                                      f"✅ Feito:\n{rem['text']}\n\n"
                                      f"🔁 Próximo aviso {fmt_dt(due)}.")
                    else:
                        rem["status"] = "done"
                        if message_id:
                            self.edit(message_id, f"✅ Feito:\n{rem['text']}")
                elif action == "snooze":
                    rem["status"] = "pending"
                    rem["repeats_sent"] = 0
                    rem["due"] = time.time() + 15 * 60
                    answer = "Adiado 15 min ⏰"
                    if message_id:
                        self.edit(message_id,
                                  f"⏰ Adiado pra {fmt_dt(rem['due'])}:\n{rem['text']}")
                elif action == "cancel":
                    rem["status"] = "cancelled"
                    answer = "Cancelado ✖"
                    if message_id:
                        self.edit(message_id, f"✖ Cancelado:\n{rem['text']}")
                self.save()
            else:
                answer = "Esse lembrete já foi resolvido."
        try:
            call("answerCallbackQuery",
                 {"callback_query_id": callback.get("id"), "text": answer})
        except RuntimeError as exc:
            log(f"answerCallback falhou: {exc}")

    def handle_update(self, update):
        message = update.get("message")
        callback = update.get("callback_query")
        inline = update.get("inline_query")
        if inline:
            if (inline.get("from") or {}).get("id") != self.chat_id:
                log("inline query de usuário não autorizado ignorada")
                return
            try:
                call("answerInlineQuery", {
                    "inline_query_id": inline.get("id"),
                    "results": [{"type": "game", "id": "flappy",
                                 "game_short_name": GAME_SHORT_NAME}],
                    "cache_time": 0,
                })
            except RuntimeError as exc:
                log(f"answerInlineQuery falhou: {exc}")
            return
        if message:
            if (message.get("chat") or {}).get("id") != self.chat_id:
                log("mensagem de chat não autorizado ignorada")
                return
            text = message.get("text")
            if text:
                self.handle_command(text)
        elif callback:
            if (callback.get("from") or {}).get("id") != self.chat_id:
                log("callback de usuário não autorizado ignorado")
                return
            self.handle_callback(callback)

    def run(self):
        try:
            call("setMyCommands", {"commands": [
                {"command": name, "description": desc} for name, desc in COMMANDS
            ]})
            log("menu de comandos configurado")
        except RuntimeError as exc:
            log(f"setMyCommands falhou: {exc}")
        log("engine iniciado")
        while True:
            try:
                with open(HEARTBEAT_FILE, "w", encoding="utf-8") as fh:
                    fh.write(str(int(time.time())))
                self.process_due()
                updates = call("getUpdates", {
                    "offset": self.state["offset"],
                    "timeout": 5,
                    "allowed_updates": ["message", "callback_query", "inline_query"],
                }, timeout=20)
                for update in updates or []:
                    self.state["offset"] = update["update_id"] + 1
                    self.handle_update(update)
                    self.save()
            except Exception as exc:  # keep the bot alive through API hiccups
                log(f"erro no loop: {exc}")
                time.sleep(5)


def self_test():
    base = datetime(2026, 12, 31, 15, 0, tzinfo=TZ)
    assert parse_when("15", base)[1] == 10
    assert parse_when("1", base)[1] == 1
    assert parse_when("1h30", base)[0] == (base + timedelta(minutes=90)).timestamp()
    assert parse_when("16:53", base)[0] == base.replace(hour=16, minute=53).timestamp()
    assert parse_when("14:00", base)[0] == (base.replace(hour=14, minute=0)
                                           + timedelta(days=1)).timestamp()
    assert parse_when("abc", base) is None
    assert shift_for(date(2026, 12, 31)) == "folga"
    assert shift_for(date(2027, 1, 1)).startswith("plantão")
    assert shift_for(date(2027, 1, 2)) == "folga"
    print("self-test ok")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        Bot().run()
