import http.server
import json
import os
import random
import threading
import time
import urllib.parse
import uuid

PORT = int(os.environ.get("PORT", 8080))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

CHARACTERS = ["duque", "capitao", "assassino", "condessa", "embaixador"]
CHAR_NAMES = {
    "duque": "Duque",
    "capitao": "Capitão",
    "assassino": "Assassino",
    "condessa": "Condessa",
    "embaixador": "Embaixador",
}

TEAM_NAMES = {"blue": "Time Azul", "red": "Time Vermelho"}

ACTION_META = {
    "INCOME": {"label": "Renda", "claim": None, "blockers": [], "target": False},
    "FOREIGN_AID": {"label": "Ajuda Externa", "claim": None, "blockers": ["duque"], "target": False},
    "COUP": {"label": "Golpe de Estado", "claim": None, "blockers": [], "target": True},
    "TAX": {"label": "Taxas (Duque)", "claim": "duque", "blockers": [], "target": False},
    "STEAL": {"label": "Extorquir (Capitão)", "claim": "capitao", "blockers": ["capitao", "embaixador"], "target": True},
    "ASSASSINATE": {"label": "Assassinar (Assassino)", "claim": "assassino", "blockers": ["condessa"], "target": True},
    "EXCHANGE": {"label": "Trocar (Embaixador)", "claim": "embaixador", "blockers": [], "target": False},
}

BOT_PROFILES = [
    {"name": "Barão Valério", "profile": "strategist"},
    {"name": "Lady Beatriz", "profile": "bluffer"},
    {"name": "Conde Marcos", "profile": "strategist"},
    {"name": "Duquesa Sofia", "profile": "bluffer"},
    {"name": "Lorde Henrique", "profile": "strategist"},
    {"name": "Condessa Clara", "profile": "bluffer"},
    {"name": "Dom Otávio", "profile": "strategist"},
]


def normalize_key(name):
    s = os.path.splitext(name)[0].lower().strip()
    return (
        s.replace("ã", "a")
        .replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
    )


def find_card_assets():
    wanted = {"verso", "duque", "capitao", "assassino", "condessa", "embaixador"}
    found = {}
    exts = (".png", ".jpg", ".jpeg", ".webp")
    for folder in (ASSETS_DIR, BASE_DIR):
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            if not fname.lower().endswith(exts):
                continue
            key = normalize_key(fname)
            if key in wanted and key not in found:
                found[key] = "/assets/" + urllib.parse.quote(fname)
    return found


class CoupGame:
    def __init__(self):
        self.lock = threading.RLock()
        self.players = []
        self.deck = []
        self.game_mode = "ffa"
        self.phase = "LOBBY"
        self.turn_idx = 0
        self.pending = None
        self.lose_ctx = None
        self.event_ctx = None
        self.last_event_text = ""
        self.exchange_pool = []
        self.passed = set()
        self.logs = []
        self.winner_id = None
        self.winner_team = None
        self.bot_next_act = 0

    def max_players(self):
        return 8 if self.game_mode == "teams" else 5

    def log(self, msg):
        ts = time.strftime("%H:%M")
        self.logs.append(f"[{ts}] {msg}")
        if len(self.logs) > 80:
            self.logs = self.logs[-80:]

    def get_player(self, pid):
        for p in self.players:
            if p["id"] == pid:
                return p
        return None

    def alive_players(self):
        return [p for p in self.players if p["alive"]]

    def alive_humans(self):
        return [p for p in self.players if p["alive"] and not p["is_bot"]]

    def has_bots(self):
        return any(p["is_bot"] for p in self.players)

    def current_player(self):
        if not self.players:
            return None
        return self.players[self.turn_idx % len(self.players)]

    def set_mode(self, mode):
        with self.lock:
            if self.phase != "LOBBY":
                return False, "Só é possível mudar o modo no Lobby."
            if mode not in ("ffa", "teams"):
                return False, "Modo inválido."
            if mode == "ffa" and len(self.players) > 5:
                return False, "Remova jogadores até ficarem no máximo 5 para jogar Cada um por si."
            self.game_mode = mode
            if mode == "teams":
                for idx, p in enumerate(self.players):
                    p["team"] = "blue" if idx % 2 == 0 else "red"
            self.log("Modo alterado para: " + ("Em Equipes (2x2 / 3x3 / 4x4)" if mode == "teams" else "Cada um por si"))
            return True, None

    def switch_team(self, pid):
        with self.lock:
            if self.phase != "LOBBY" or self.game_mode != "teams":
                return False, "Troca de time disponível apenas no Lobby em modo Equipes."
            p = self.get_player(pid)
            if not p:
                return False, "Jogador não encontrado."
            p["team"] = "red" if p.get("team") == "blue" else "blue"
            return True, None

    def add_player(self, name, is_bot=False, profile=None, team=None):
        with self.lock:
            if self.phase != "LOBBY":
                return None, "Partida já está em andamento."
            limit = self.max_players()
            if len(self.players) >= limit:
                return None, f"Limite máximo de {limit} jogadores neste modo."
            if is_bot and not profile:
                used = {p["name"] for p in self.players}
                pick = next((b for b in BOT_PROFILES if b["name"] not in used), BOT_PROFILES[0])
                name = pick["name"]
                profile = pick["profile"]
            if not team:
                blues = sum(1 for p in self.players if p.get("team") == "blue")
                reds = sum(1 for p in self.players if p.get("team") == "red")
                team = "blue" if blues <= reds else "red"
            clean_name = (name or "Jogador").strip()[:18]
            pid = str(uuid.uuid4())[:8]
            self.players.append({
                "id": pid,
                "name": clean_name,
                "is_bot": is_bot,
                "profile": profile,
                "team": team,
                "coins": 2,
                "cards": [],
                "alive": True,
            })
            self.log(f"{clean_name} entrou na mesa.")
            return pid, None

    def start_solo(self, human_name, mode="ffa"):
        with self.lock:
            if self.phase != "LOBBY":
                return None, "Partida já está em andamento. Reinicie a mesa no Log."
            humans = [p for p in self.players if not p["is_bot"]]
            if len(humans) > 1:
                return None, "Há outros jogadores humanos no Lobby."
            self.game_mode = "teams" if mode == "teams" else "ffa"
            self.players = [p for p in self.players if not p["is_bot"]]
            if humans:
                pid = humans[0]["id"]
                humans[0]["team"] = "blue"
                if human_name and human_name.strip():
                    humans[0]["name"] = human_name.strip()[:18]
            else:
                pid, err = self.add_player(human_name or "Você", is_bot=False, team="blue")
                if err:
                    return None, err

            if self.game_mode == "teams":
                self.add_player("Barão Valério", is_bot=True, profile="strategist", team="blue")
                self.add_player("Lady Beatriz", is_bot=True, profile="bluffer", team="red")
                self.add_player("Conde Marcos", is_bot=True, profile="strategist", team="red")
            else:
                self.add_player("Barão Valério", is_bot=True, profile="strategist")
                self.add_player("Lady Beatriz", is_bot=True, profile="bluffer")

            ok, err = self.start_game()
            if not ok:
                return None, err
            return pid, None

    def remove_player(self, pid):
        with self.lock:
            if self.phase != "LOBBY":
                return False, "Só é possível remover no lobby."
            p = self.get_player(pid)
            if p:
                self.players = [x for x in self.players if x["id"] != pid]
                self.log(f"{p['name']} saiu da mesa.")
                return True, None
            return False, "Jogador não encontrado."

    def reset_to_lobby(self):
        with self.lock:
            self.phase = "LOBBY"
            self.deck = []
            self.pending = None
            self.lose_ctx = None
            self.event_ctx = None
            self.last_event_text = ""
            self.exchange_pool = []
            self.passed = set()
            self.winner_id = None
            self.winner_team = None
            for p in self.players:
                p["coins"] = 2
                p["cards"] = []
                p["alive"] = True
            self.log("Partida reiniciada para o Lobby.")

    def start_game(self):
        with self.lock:
            n = len(self.players)
            if self.game_mode == "teams":
                blues = [p for p in self.players if p.get("team") == "blue"]
                reds = [p for p in self.players if p.get("team") == "red"]
                if len(blues) != len(reds) or len(blues) not in (2, 3, 4):
                    return False, "No modo Em Equipes, forme times iguais: 2x2, 3x3 ou 4x4."
                interleaved = []
                for b, r in zip(blues, reds):
                    interleaved.extend([b, r])
                self.players = interleaved
            else:
                if n < 2:
                    return False, "Precisa de pelo menos 2 jogadores."

            copies = 3 if n <= 6 else 4
            self.deck = []
            for c in CHARACTERS:
                self.deck.extend([c] * copies)
            random.shuffle(self.deck)

            for p in self.players:
                p["coins"] = 2
                p["alive"] = True
                p["cards"] = [
                    {"char": self.deck.pop(), "revealed": False},
                    {"char": self.deck.pop(), "revealed": False},
                ]

            self.turn_idx = random.randrange(len(self.players))
            self.phase = "TURN_ACTION"
            self.pending = None
            self.lose_ctx = None
            self.event_ctx = None
            self.last_event_text = ""
            self.exchange_pool = []
            self.passed = set()
            self.winner_id = None
            self.winner_team = None
            self.logs = []
            mode_lbl = f"Equipes {n//2}x{n//2}" if self.game_mode == "teams" else f"{n} jogadores"
            self.log(f"Jogo iniciado ({mode_lbl}, {copies * 5} cartas — {copies}x cada).")
            self.log(f"Vez de {self.current_player()['name']}.")
            self.bot_next_act = time.time() + 1.0
            return True, None

    def _check_winner(self):
        alive = self.alive_players()
        if self.game_mode == "teams":
            alive_teams = {p["team"] for p in alive}
            if len(alive_teams) == 1:
                self.winner_team = next(iter(alive_teams))
                self.phase = "GAME_OVER"
                self.event_ctx = None
                self.log(f"🏆 {TEAM_NAMES[self.winner_team]} venceu o Coup!")
                return True
            return False
        else:
            if len(alive) == 1:
                self.winner_id = alive[0]["id"]
                self.phase = "GAME_OVER"
                self.event_ctx = None
                self.log(f"🏆 {alive[0]['name']} venceu o Coup!")
                return True
            return False

    def _pause_event(self, title, detail, next_step):
        self.last_event_text = f"{title}: {detail}"
        if not self.alive_humans():
            self._run_next_step(next_step)
            return
        self.event_ctx = {
            "title": title,
            "detail": detail,
            "ack_by": set(),
            "next_step": next_step,
        }
        self.phase = "EVENT_ACK"

    def _run_next_step(self, step):
        kind = step["kind"]
        if kind == "NEXT_TURN":
            self._advance_turn()
        elif kind == "AFTER_LOSE":
            self._after_lose(step["after_ctx"])

    def ack_event(self, pid):
        with self.lock:
            if self.phase != "EVENT_ACK" or not self.event_ctx:
                return False, "Nada para confirmar."
            p = self.get_player(pid)
            if not p or not p["alive"] or p["is_bot"]:
                return False, "Apenas jogadores humanos vivos confirmam."
            self.event_ctx["ack_by"].add(pid)
            needed = {h["id"] for h in self.alive_humans()}
            if needed.issubset(self.event_ctx["ack_by"]):
                step = self.event_ctx["next_step"]
                self.event_ctx = None
                self._run_next_step(step)
            return True, None

    def _advance_turn(self):
        if self._check_winner():
            return
        self.pending = None
        self.lose_ctx = None
        self.event_ctx = None
        self.exchange_pool = []
        self.passed = set()
        for _ in range(len(self.players)):
            self.turn_idx = (self.turn_idx + 1) % len(self.players)
            if self.players[self.turn_idx]["alive"]:
                break
        self.phase = "TURN_ACTION"
        self.log(f"Vez de {self.current_player()['name']}.")
        self.bot_next_act = time.time() + 1.0

    def _trigger_lose_influence(self, target_id, after_ctx, reason="", summary_title="", summary_prefix=""):
        target = self.get_player(target_id)
        if not target or not target["alive"]:
            self._after_lose(after_ctx)
            return
        hidden_indices = [i for i, c in enumerate(target["cards"]) if not c["revealed"]]
        ctx_meta = {
            "player_id": target_id,
            "after": after_ctx,
            "reason": reason,
            "summary_title": summary_title,
            "summary_prefix": summary_prefix,
        }
        if len(hidden_indices) == 1:
            self._apply_lose_card(target, hidden_indices[0], ctx_meta)
        else:
            self.lose_ctx = ctx_meta
            self.phase = "CHOOSE_LOSE_CARD"
            self.bot_next_act = time.time() + 0.8

    def _apply_lose_card(self, target, card_idx, ctx_meta):
        card = target["cards"][card_idx]
        card["revealed"] = True
        lost_name = CHAR_NAMES[card["char"]]
        self.log(f"💀 {target['name']} perdeu {lost_name}.")
        eliminated = False
        if not any(not c["revealed"] for c in target["cards"]):
            target["alive"] = False
            target["coins"] = 0
            eliminated = True
            self.log(f"☠️ {target['name']} foi eliminado!")

        after_ctx = ctx_meta["after"]
        prefix = ctx_meta.get("summary_prefix") or ""
        title = ctx_meta.get("summary_title") or "💀 Influência Perdida"
        elim_txt = f" ({target['name']} foi eliminado!)" if eliminated else ""
        detail = f"{prefix} {target['name']} perdeu {lost_name}.{elim_txt}".strip()
        self.last_event_text = f"{title}: {detail}"

        # Se a perda encerrou o jogo, NAO troca a carta provada do vencedor!
        if self._check_winner():
            return

        # Se o jogo continua e houve uma carta provada, agora sim troca no Baralho da Corte
        swap_info = after_ctx.get("proven_swap")
        if swap_info:
            accused = self.get_player(swap_info[0])
            if accused and accused["alive"]:
                self._swap_proven_card(accused, swap_info[1])
                detail += f" {accused['name']} devolveu {CHAR_NAMES[swap_info[1]]} ao baralho e comprou outra."

        self._pause_event(title, detail, {"kind": "AFTER_LOSE", "after_ctx": after_ctx})

    def _after_lose(self, after_ctx):
        kind = after_ctx["kind"]
        if kind == "NEXT_TURN":
            self._advance_turn()
        elif kind == "AFTER_FAILED_ACTION_CHALLENGE":
            action = self.pending
            meta = ACTION_META[action["type"]]
            target = self.get_player(action["target"]) if action["target"] else None
            if meta["blockers"] and target and target["alive"]:
                self.phase = "BLOCK_WINDOW"
                self.passed = set()
                self.bot_next_act = time.time() + 0.8
            else:
                self._resolve_action()
        elif kind == "AFTER_FAILED_BLOCK_CHALLENGE":
            self.log("O bloqueio foi mantido.")
            self._advance_turn()
        elif kind == "AFTER_CAUGHT_BLOCK_BLUFF":
            self._resolve_action()

    def _resolve_action(self):
        act = self.pending
        actor = self.get_player(act["actor"])
        target = self.get_player(act["target"]) if act["target"] else None
        atype = act["type"]

        if atype == "FOREIGN_AID":
            actor["coins"] += 2
            msg = f"{actor['name']} recebeu +2 moedas com Ajuda Externa."
            self.log(f"🪙 {msg}")
            self._pause_event("🪙 Ajuda Externa Aceita", msg, {"kind": "NEXT_TURN"})
        elif atype == "TAX":
            actor["coins"] += 3
            msg = f"{actor['name']} recebeu +3 moedas (Duque)."
            self.log(f"🪙 {msg}")
            self._pause_event("👑 Taxas (Duque)", msg, {"kind": "NEXT_TURN"})
        elif atype == "STEAL":
            if target and target["alive"]:
                stolen = min(2, target["coins"])
                target["coins"] -= stolen
                actor["coins"] += stolen
                msg = f"{actor['name']} extorquiu {stolen} moeda(s) de {target['name']}."
                self.log(f"🪙 {msg}")
                self._pause_event("🏴‍☠️ Extorquir (Capitão)", msg, {"kind": "NEXT_TURN"})
            else:
                self._advance_turn()
        elif atype == "ASSASSINATE":
            if target and target["alive"]:
                self.log(f"🗡️ Assassinato de {actor['name']} contra {target['name']} concluído!")
                self._trigger_lose_influence(
                    target["id"],
                    {"kind": "NEXT_TURN"},
                    reason=f"🗡️ {actor['name']} assassinou você! Escolha uma carta para perder.",
                    summary_title="🗡️ Assassinato Concluído",
                    summary_prefix=f"{actor['name']} assassinou {target['name']}!",
                )
            else:
                self._advance_turn()
        elif atype == "EXCHANGE":
            drawn = [self.deck.pop() for _ in range(2) if self.deck]
            hidden = [c["char"] for c in actor["cards"] if not c["revealed"]]
            self.exchange_pool = hidden + drawn
            self.phase = "AMBASSADOR_EXCHANGE"
            self.log(f"🃏 {actor['name']} comprou {len(drawn)} carta(s) (Embaixador).")
            self.bot_next_act = time.time() + 0.9

    def _swap_proven_card(self, player, claimed_char):
        for c in player["cards"]:
            if not c["revealed"] and c["char"] == claimed_char:
                self.deck.append(c["char"])
                random.shuffle(self.deck)
                c["char"] = self.deck.pop()
                self.log(f"🔄 {player['name']} devolveu {CHAR_NAMES[claimed_char]} ao baralho e comprou nova carta.")
                return True
        return False

    def _allies_ids(self, pid):
        if self.game_mode != "teams":
            return {pid}
        p = self.get_player(pid)
        if not p:
            return {pid}
        return {x["id"] for x in self.alive_players() if x["team"] == p["team"]}

    def perform_action(self, pid, atype, target_id=None):
        with self.lock:
            if self.phase != "TURN_ACTION":
                return False, "Não é hora de escolher ação."
            actor = self.current_player()
            if not actor or actor["id"] != pid:
                return False, "Não é a sua vez."
            if atype not in ACTION_META:
                return False, "Ação inválida."
            if actor["coins"] >= 10 and atype != "COUP":
                return False, "Com 10+ moedas você é obrigado a dar um Golpe de Estado!"

            meta = ACTION_META[atype]
            target = None
            if meta["target"]:
                target = self.get_player(target_id)
                if not target or not target["alive"] or target["id"] == pid:
                    return False, "Toque em um adversário vivo na mesa para escolher o alvo."
                if self.game_mode == "teams" and target["team"] == actor["team"]:
                    return False, "Você não pode atacar alguém da sua própria equipe!"

            if atype == "INCOME":
                actor["coins"] += 1
                msg = f"{actor['name']} pegou Renda (+1 moeda)."
                self.log(f"🪙 {msg}")
                if self.has_bots() or actor["is_bot"]:
                    self._pause_event("🪙 Renda", msg, {"kind": "NEXT_TURN"})
                else:
                    self._advance_turn()
                return True, None

            if atype == "COUP":
                if actor["coins"] < 7:
                    return False, "Precisa de 7 moedas para o Golpe."
                actor["coins"] -= 7
                self.log(f"⚔️ {actor['name']} deu Golpe de Estado em {target['name']}!")
                self._trigger_lose_influence(
                    target["id"],
                    {"kind": "NEXT_TURN"},
                    reason=f"⚔️ {actor['name']} deu Golpe de Estado em você! Escolha uma carta para perder.",
                    summary_title="⚔️ Golpe de Estado",
                    summary_prefix=f"{actor['name']} pagou 7 moedas e deu Golpe em {target['name']}!",
                )
                return True, None

            if atype == "ASSASSINATE":
                if actor["coins"] < 3:
                    return False, "Precisa de 3 moedas para assassinar."
                actor["coins"] -= 3

            self.pending = {
                "type": atype,
                "actor": pid,
                "target": target["id"] if target else None,
                "blocker": None,
                "block_char": None,
            }
            self.passed = self._allies_ids(pid)
            self.phase = "REACTION_WINDOW"

            target_txt = f" em {target['name']}" if target else ""
            self.log(f"📢 {actor['name']} declarou {meta['label']}{target_txt}.")
            self.bot_next_act = time.time() + 0.8
            return True, None

    def pass_reaction(self, pid):
        with self.lock:
            p = self.get_player(pid)
            if not p or not p["alive"]:
                return False, "Jogador inválido."
            if self.phase == "REACTION_WINDOW":
                if pid == self.pending["actor"]:
                    return False, "Aguardando outros jogadores."
                self.passed.add(pid)
                others = {x["id"] for x in self.alive_players()} - self._allies_ids(self.pending["actor"])
                if others.issubset(self.passed):
                    self._resolve_action()
                else:
                    self.bot_next_act = time.time() + 0.65
                return True, None
            elif self.phase == "BLOCK_WINDOW":
                if pid != self.pending["target"]:
                    return False, "Apenas o alvo decide."
                self._resolve_action()
                return True, None
            elif self.phase == "BLOCK_REACTION_WINDOW":
                if pid == self.pending["blocker"]:
                    return False, "Aguardando outros jogadores."
                self.passed.add(pid)
                others = {x["id"] for x in self.alive_players()} - self._allies_ids(self.pending["blocker"])
                if others.issubset(self.passed):
                    blocker = self.get_player(self.pending["blocker"])
                    bchar = CHAR_NAMES[self.pending["block_char"]]
                    msg = f"{blocker['name']} bloqueou a ação usando {bchar}."
                    self.log(f"🛡️ {msg}")
                    self._pause_event("🛡️ Bloqueio Aceito", msg, {"kind": "NEXT_TURN"})
                else:
                    self.bot_next_act = time.time() + 0.65
                return True, None
            return False, "Nenhuma reação pendente."

    def block_action(self, pid, claimed_char):
        with self.lock:
            p = self.get_player(pid)
            if not p or not p["alive"]:
                return False, "Jogador inválido."
            if self.phase not in ("REACTION_WINDOW", "BLOCK_WINDOW"):
                return False, "Não é possível bloquear agora."
            act = self.pending
            meta = ACTION_META[act["type"]]
            if claimed_char not in meta["blockers"]:
                return False, "Esse personagem não bloqueia essa ação."
            actor = self.get_player(act["actor"])
            if act["type"] == "FOREIGN_AID":
                if pid == act["actor"]:
                    return False, "Você não pode bloquear a si mesmo."
                if self.game_mode == "teams" and actor and p["team"] == actor["team"]:
                    return False, "Não faz sentido bloquear seu aliado."
            elif pid != act["target"]:
                return False, "Apenas o alvo pode bloquear."

            act["blocker"] = pid
            act["block_char"] = claimed_char
            self.passed = self._allies_ids(pid)
            self.phase = "BLOCK_REACTION_WINDOW"
            self.log(f"🛡️ {p['name']} bloqueou com {CHAR_NAMES[claimed_char]}!")
            self.bot_next_act = time.time() + 0.8
            return True, None

    def challenge(self, pid):
        with self.lock:
            challenger = self.get_player(pid)
            if not challenger or not challenger["alive"]:
                return False, "Jogador inválido."

            if self.phase == "REACTION_WINDOW":
                act = self.pending
                claimed = ACTION_META[act["type"]]["claim"]
                if not claimed:
                    return False, "Esta ação não pode ser contestada."
                if pid == act["actor"]:
                    return False, "Você não pode contestar a si mesmo."
                accused = self.get_player(act["actor"])
                if self.game_mode == "teams" and challenger["team"] == accused["team"]:
                    return False, "Você não pode contestar alguém da sua equipe."
                self.log(f"⚡ {challenger['name']} contestou {accused['name']} ({CHAR_NAMES[claimed]})!")

                has_it = any((not c["revealed"]) and c["char"] == claimed for c in accused["cards"])
                if has_it:
                    self.log(f"🛡️ {accused['name']} provou ter {CHAR_NAMES[claimed]}!")
                    self._trigger_lose_influence(
                        challenger["id"],
                        {"kind": "AFTER_FAILED_ACTION_CHALLENGE", "proven_swap": (accused["id"], claimed)},
                        reason=f"❌ Contestação falhou! {accused['name']} TINHA {CHAR_NAMES[claimed]}. Escolha uma carta sua para perder.",
                        summary_title="⚡ Contestação Falhou!",
                        summary_prefix=f"{challenger['name']} contestou {accused['name']}, mas {accused['name']} provou ter {CHAR_NAMES[claimed]}!",
                    )
                else:
                    self.log(f"❌ {accused['name']} estava blefando!")
                    refund_txt = ""
                    if act["type"] == "ASSASSINATE":
                        accused["coins"] += 3
                        refund_txt = " (3 moedas devolvidas)"
                        self.log(f"🪙 3 moedas devolvidas para {accused['name']}.")
                    self._trigger_lose_influence(
                        accused["id"],
                        {"kind": "NEXT_TURN"},
                        reason=f"⚡ {challenger['name']} pegou o seu blefe de {CHAR_NAMES[claimed]}! Escolha uma carta para perder.",
                        summary_title="⚡ Blefe Descoberto!",
                        summary_prefix=f"{challenger['name']} contestou {accused['name']} ({CHAR_NAMES[claimed]}) e pegou o blefe{refund_txt}!",
                    )
                return True, None

            elif self.phase == "BLOCK_REACTION_WINDOW":
                act = self.pending
                claimed = act["block_char"]
                if pid == act["blocker"]:
                    return False, "Você não pode contestar seu próprio bloqueio."
                accused = self.get_player(act["blocker"])
                if self.game_mode == "teams" and challenger["team"] == accused["team"]:
                    return False, "Você não pode contestar seu aliado."
                self.log(f"⚡ {challenger['name']} contestou bloqueio de {accused['name']} ({CHAR_NAMES[claimed]})!")

                has_it = any((not c["revealed"]) and c["char"] == claimed for c in accused["cards"])
                if has_it:
                    self.log(f"🛡️ {accused['name']} provou ter {CHAR_NAMES[claimed]}!")
                    self._trigger_lose_influence(
                        challenger["id"],
                        {"kind": "AFTER_FAILED_BLOCK_CHALLENGE", "proven_swap": (accused["id"], claimed)},
                        reason=f"❌ Contestação falhou! {accused['name']} TINHA {CHAR_NAMES[claimed]}. Escolha uma carta sua para perder.",
                        summary_title="🛡️ Bloqueio Confirmado!",
                        summary_prefix=f"{challenger['name']} contestou o bloqueio, mas {accused['name']} provou ter {CHAR_NAMES[claimed]}!",
                    )
                else:
                    self.log(f"❌ {accused['name']} blefou no bloqueio!")
                    self._trigger_lose_influence(
                        accused["id"],
                        {"kind": "AFTER_CAUGHT_BLOCK_BLUFF"},
                        reason=f"⚡ {challenger['name']} pegou seu blefe de {CHAR_NAMES[claimed]} no bloqueio! Escolha uma carta para perder.",
                        summary_title="⚡ Blefe no Bloqueio!",
                        summary_prefix=f"{challenger['name']} pegou o blefe de {accused['name']} ({CHAR_NAMES[claimed]})!",
                    )
                return True, None

            return False, "Nada para contestar agora."

    def choose_lose_card(self, pid, card_idx):
        with self.lock:
            if self.phase != "CHOOSE_LOSE_CARD" or not self.lose_ctx:
                return False, "Não é hora de escolher carta."
            if self.lose_ctx["player_id"] != pid:
                return False, "Não é você quem perde carta."
            p = self.get_player(pid)
            if card_idx < 0 or card_idx >= len(p["cards"]) or p["cards"][card_idx]["revealed"]:
                return False, "Carta inválida."
            self._apply_lose_card(p, card_idx, self.lose_ctx)
            return True, None

    def finish_exchange(self, pid, keep_indices):
        with self.lock:
            if self.phase != "AMBASSADOR_EXCHANGE":
                return False, "Não está em fase de troca."
            actor = self.current_player()
            if not actor or actor["id"] != pid:
                return False, "Não é você quem está trocando."
            hidden_slots = [i for i, c in enumerate(actor["cards"]) if not c["revealed"]]
            if len(keep_indices) != len(hidden_slots) or len(set(keep_indices)) != len(hidden_slots):
                return False, f"Escolha exatamente {len(hidden_slots)} carta(s)."
            if any(idx < 0 or idx >= len(self.exchange_pool) for idx in keep_indices):
                return False, "Seleção inválida."

            kept = [self.exchange_pool[i] for i in keep_indices]
            returned = [c for i, c in enumerate(self.exchange_pool) if i not in keep_indices]
            for slot_idx, new_char in zip(hidden_slots, kept):
                actor["cards"][slot_idx]["char"] = new_char
            self.deck.extend(returned)
            random.shuffle(self.deck)
            msg = f"{actor['name']} concluiu a troca de cartas (Embaixador)."
            self.log(f"🃏 {msg}")
            self._pause_event("🃏 Troca Concluída", msg, {"kind": "NEXT_TURN"})
            return True, None

    def _count_known_cards(self, viewer_bot, char_name):
        revealed = sum(1 for p in self.players for c in p["cards"] if c["revealed"] and c["char"] == char_name)
        in_hand = sum(1 for c in viewer_bot["cards"] if not c["revealed"] and c["char"] == char_name)
        return revealed + in_hand

    def _max_copies_in_deck(self):
        return 3 if len(self.players) <= 6 else 4

    def tick(self):
        with self.lock:
            now = time.time()
            if now < self.bot_next_act:
                return

            if self.phase == "TURN_ACTION":
                actor = self.current_player()
                if actor and actor["is_bot"]:
                    self._bot_take_turn(actor)
            elif self.phase == "CHOOSE_LOSE_CARD" and self.lose_ctx:
                p = self.get_player(self.lose_ctx["player_id"])
                if p and p["is_bot"]:
                    hidden = [i for i, c in enumerate(p["cards"]) if not c["revealed"]]
                    self._apply_lose_card(p, random.choice(hidden), self.lose_ctx)
            elif self.phase == "AMBASSADOR_EXCHANGE":
                actor = self.current_player()
                if actor and actor["is_bot"]:
                    hidden_slots = [i for i, c in enumerate(actor["cards"]) if not c["revealed"]]
                    prio = ["duque", "condessa", "assassino", "capitao", "embaixador"] if actor.get("profile") == "strategist" else ["assassino", "capitao", "duque", "embaixador", "condessa"]
                    ranked = sorted(range(len(self.exchange_pool)), key=lambda idx: prio.index(self.exchange_pool[idx]))
                    self.finish_exchange(actor["id"], ranked[:len(hidden_slots)])
            elif self.phase in ("REACTION_WINDOW", "BLOCK_WINDOW", "BLOCK_REACTION_WINDOW"):
                self._bot_react()

    def _bot_take_turn(self, bot):
        targets = [
            p for p in self.alive_players()
            if p["id"] != bot["id"] and (self.game_mode != "teams" or p["team"] != bot["team"])
        ]
        if not targets:
            return
        targets_sorted = sorted(targets, key=lambda t: (sum(1 for c in t["cards"] if not c["revealed"]), t["coins"]), reverse=True)
        target = targets_sorted[0]
        my_chars = {c["char"] for c in bot["cards"] if not c["revealed"]}
        is_bluffer = (bot.get("profile") == "bluffer")

        if bot["coins"] >= 10:
            atype = "COUP"
        elif bot["coins"] >= 7 and (not is_bluffer or random.random() < 0.85):
            atype = "COUP"
        elif "assassino" in my_chars and bot["coins"] >= 3 and random.random() < 0.78:
            atype = "ASSASSINATE"
        elif "duque" in my_chars and random.random() < 0.8:
            atype = "TAX"
        elif "capitao" in my_chars and any(t["coins"] > 0 for t in targets) and random.random() < 0.75:
            rich = [t for t in targets_sorted if t["coins"] > 0]
            target = rich[0]
            atype = "STEAL"
        elif "embaixador" in my_chars and random.random() < 0.4:
            atype = "EXCHANGE"
        elif is_bluffer and random.random() < 0.42:
            opts = ["TAX", "EXCHANGE"]
            if bot["coins"] >= 3:
                opts.append("ASSASSINATE")
            if any(t["coins"] > 0 for t in targets):
                opts.append("STEAL")
            atype = random.choice(opts)
            if atype == "STEAL":
                target = [t for t in targets_sorted if t["coins"] > 0][0]
        elif (not is_bluffer) and random.random() < 0.12:
            atype = random.choice(["TAX", "FOREIGN_AID"])
        else:
            atype = "FOREIGN_AID" if random.random() < 0.3 else "INCOME"

        self.perform_action(bot["id"], atype, target["id"])

    def _bot_react(self):
        act = self.pending
        max_copies = self._max_copies_in_deck()
        for b in [p for p in self.alive_players() if p["is_bot"]]:
            bid = b["id"]
            is_bluffer = (b.get("profile") == "bluffer")
            my_chars = {c["char"] for c in b["cards"] if not c["revealed"]}
            hidden_count = sum(1 for c in b["cards"] if not c["revealed"])

            if self.phase == "BLOCK_WINDOW" and bid == act["target"]:
                possible = [c for c in ACTION_META[act["type"]]["blockers"] if c in my_chars]
                if possible:
                    self.block_action(bid, possible[0])
                elif act["type"] == "ASSASSINATE" and (hidden_count == 1 or (is_bluffer and random.random() < 0.38)):
                    self.block_action(bid, "condessa")
                elif act["type"] == "STEAL" and is_bluffer and random.random() < 0.25:
                    self.block_action(bid, random.choice(["capitao", "embaixador"]))
                else:
                    self.pass_reaction(bid)
                return

            elif self.phase == "REACTION_WINDOW" and bid != act["actor"] and bid not in self.passed:
                actor = self.get_player(act["actor"])
                if self.game_mode == "teams" and actor and actor["team"] == b["team"]:
                    continue
                claimed = ACTION_META[act["type"]]["claim"]
                if claimed and self._count_known_cards(b, claimed) >= max_copies:
                    self.challenge(bid)
                    return

                if bid == act["target"]:
                    possible = [c for c in ACTION_META[act["type"]]["blockers"] if c in my_chars]
                    if possible:
                        self.block_action(bid, possible[0])
                        return
                    if act["type"] == "ASSASSINATE" and (hidden_count == 1 or (is_bluffer and random.random() < 0.38)):
                        self.block_action(bid, "condessa")
                        return
                    if act["type"] == "STEAL" and is_bluffer and random.random() < 0.22:
                        self.block_action(bid, random.choice(["capitao", "embaixador"]))
                        return

                if act["type"] == "FOREIGN_AID":
                    if "duque" in my_chars and random.random() < 0.85:
                        self.block_action(bid, "duque")
                        return
                    if is_bluffer and random.random() < 0.22:
                        self.block_action(bid, "duque")
                        return

                chal_prob = 0.20 if is_bluffer else 0.08
                if claimed and random.random() < chal_prob:
                    self.challenge(bid)
                    return

                self.pass_reaction(bid)
                return

            elif self.phase == "BLOCK_REACTION_WINDOW" and bid != act["blocker"] and bid not in self.passed:
                blocker = self.get_player(act["blocker"])
                if self.game_mode == "teams" and blocker and blocker["team"] == b["team"]:
                    continue
                claimed = act["block_char"]
                if claimed and self._count_known_cards(b, claimed) >= max_copies:
                    self.challenge(bid)
                    return
                chal_prob = 0.22 if is_bluffer else 0.09
                if act["actor"] == bid and random.random() < (chal_prob + 0.12):
                    self.challenge(bid)
                    return
                if random.random() < chal_prob:
                    self.challenge(bid)
                    return
                self.pass_reaction(bid)
                return

    def serialize(self, viewer_id):
        with self.lock:
            players_view = []
            for idx, p in enumerate(self.players):
                is_me = p["id"] == viewer_id
                cards_view = []
                for c in p["cards"]:
                    if c["revealed"] or is_me or self.phase == "GAME_OVER":
                        cards_view.append({"char": c["char"], "revealed": c["revealed"]})
                    else:
                        cards_view.append({"char": None, "revealed": False})
                players_view.append({
                    "id": p["id"],
                    "name": p["name"],
                    "is_bot": p["is_bot"],
                    "profile": p.get("profile"),
                    "team": p.get("team", "blue"),
                    "coins": p["coins"],
                    "alive": p["alive"],
                    "cards": cards_view,
                    "is_turn": (self.phase != "LOBBY" and idx == (self.turn_idx % len(self.players))),
                })

            waiting_for = []
            if self.phase == "REACTION_WINDOW" and self.pending:
                allies = self._allies_ids(self.pending["actor"])
                waiting_for = [p["name"] for p in self.alive_players() if p["id"] not in allies and p["id"] not in self.passed]
            elif self.phase == "BLOCK_WINDOW" and self.pending:
                t = self.get_player(self.pending["target"])
                if t:
                    waiting_for = [t["name"]]
            elif self.phase == "BLOCK_REACTION_WINDOW" and self.pending:
                allies = self._allies_ids(self.pending["blocker"])
                waiting_for = [p["name"] for p in self.alive_players() if p["id"] not in allies and p["id"] not in self.passed]
            elif self.phase == "EVENT_ACK" and self.event_ctx:
                waiting_for = [h["name"] for h in self.alive_humans() if h["id"] not in self.event_ctx["ack_by"]]

            event_view = None
            if self.phase == "EVENT_ACK" and self.event_ctx:
                event_view = {
                    "title": self.event_ctx["title"],
                    "detail": self.event_ctx["detail"],
                    "acked": viewer_id in self.event_ctx["ack_by"],
                }

            actor = self.current_player()
            return {
                "phase": self.phase,
                "game_mode": self.game_mode,
                "max_players": self.max_players(),
                "players": players_view,
                "deck_count": len(self.deck),
                "current_player_id": actor["id"] if actor else None,
                "pending": self.pending,
                "lose_player_id": self.lose_ctx["player_id"] if self.lose_ctx else None,
                "lose_reason": self.lose_ctx.get("reason", "") if self.lose_ctx else "",
                "event": event_view,
                "last_event_text": self.last_event_text,
                "exchange_pool": self.exchange_pool if (self.phase == "AMBASSADOR_EXCHANGE" and actor and actor["id"] == viewer_id) else [],
                "passed": list(self.passed),
                "waiting_for": waiting_for,
                "logs": self.logs,
                "winner_id": self.winner_id,
                "winner_team": self.winner_team,
            }


GAME = CoupGame()


def timer_loop():
    while True:
        time.sleep(0.25)
        GAME.tick()


class CoupHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            idx_path = os.path.join(BASE_DIR, "index.html")
            if not os.path.exists(idx_path):
                self.send_error(404, "index.html not found")
                return
            with open(idx_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/assets":
            self._send_json(find_card_assets())
            return

        if path.startswith("/assets/"):
            fname = urllib.parse.unquote(os.path.basename(path[len("/assets/"):]))
            fpath = os.path.join(ASSETS_DIR, fname)
            if not os.path.isfile(fpath):
                alt = os.path.join(BASE_DIR, fname)
                if os.path.isfile(alt):
                    fpath = alt
                elif fname == "mesa.jpg":
                    for folder in (ASSETS_DIR, BASE_DIR):
                        if os.path.isdir(folder):
                            for f in os.listdir(folder):
                                if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                                    fpath = os.path.join(folder, f)
                                    break
                        if os.path.isfile(fpath):
                            break
            if not os.path.isfile(fpath):
                self.send_error(404)
                return
            ext = os.path.splitext(fpath)[1].lower()
            ctype = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
            }.get(ext, "application/octet-stream")
            with open(fpath, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/state":
            qs = urllib.parse.parse_qs(parsed.query)
            pid = qs.get("pid", [""])[0]
            self._send_json(GAME.serialize(pid))
            return

        self.send_error(404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        data = self._read_json()

        if path == "/api/mode":
            ok, err = GAME.set_mode(data.get("mode"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/switch_team":
            ok, err = GAME.switch_team(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/join":
            pid, err = GAME.add_player(data.get("name"), is_bot=bool(data.get("is_bot", False)))
            self._send_json({"ok": not err, "pid": pid, "error": err}, 200 if not err else 400)
            return

        if path == "/api/solo":
            pid, err = GAME.start_solo(data.get("name"), mode=data.get("mode", "ffa"))
            self._send_json({"ok": not err, "pid": pid, "error": err}, 200 if not err else 400)
            return

        if path == "/api/kick":
            ok, err = GAME.remove_player(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/start":
            ok, err = GAME.start_game()
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/reset":
            GAME.reset_to_lobby()
            self._send_json({"ok": True})
            return

        if path == "/api/action":
            ok, err = GAME.perform_action(data.get("pid"), data.get("type"), data.get("target_id"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/pass":
            ok, err = GAME.pass_reaction(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/ack":
            ok, err = GAME.ack_event(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/block":
            ok, err = GAME.block_action(data.get("pid"), data.get("char"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/challenge":
            ok, err = GAME.challenge(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/lose_card":
            ok, err = GAME.choose_lose_card(data.get("pid"), int(data.get("card_idx", -1)))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/exchange":
            ok, err = GAME.finish_exchange(data.get("pid"), data.get("keep_indices", []))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        self.send_error(404)


if __name__ == "__main__":
    os.makedirs(ASSETS_DIR, exist_ok=True)
    threading.Thread(target=timer_loop, daemon=True).start()
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), CoupHandler)
    print(f"Coup online rodando na porta {PORT}")
    server.serve_forever()
