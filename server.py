import http.server
import json
import os
import random
import socket
import subprocess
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

ACTION_META = {
    "INCOME": {"label": "Renda", "claim": None, "blockers": [], "target": False},
    "FOREIGN_AID": {"label": "Ajuda Externa", "claim": None, "blockers": ["duque"], "target": False},
    "COUP": {"label": "Golpe de Estado", "claim": None, "blockers": [], "target": True},
    "TAX": {"label": "Taxas (Duque)", "claim": "duque", "blockers": [], "target": False},
    "STEAL": {"label": "Extorquir (Capitão)", "claim": "capitao", "blockers": ["capita    "STEAL": {"label": "Extorquir ,
    "ASSASSINATE": {    "ASSA"Assassinar (Assassino)", "    "ASSASSIassino", "blockers": ["condessa"], "target": True},
    "EXCHANGE": {    "EXCHATro    "EXCHANGE": {    "EXCHATro    "EXCH",    "EXCHANGE": {    "EXCHATro    "EXCHANGE": {   ame:
    def __init__(self):
        self.lock = th        self.lock = th        self.lock = th        self.lock = th       self.phase = "LOBBY"
        self.turn_idx = 0
        self.pending = None
        self.lose_c        self.lose_c       ha        self.lose_c        selsed =        self.l self.deadline = None
        self.reaction_seconds = 12
        self.logs = []
        self.winner_id = None
        self.bot_next_act = 0

    def log(self, msg):
        ts = time.strftime("%H:%M")
        self.logs.append(f"[{ts}] {msg}")
        if len(self.logs) > 80:
            self.logs = self.logs[-80:]

    def get_player(self, pid):
        for p in s        for p in s        for p in s        for p in s        for p in s        for p in s        for p in s        for p      return [p for p in self.players if p["alive"]]

    def current_player(self):
        if not self.players:
            return None
        return self.players[self.turn_idx % len(self.players)]

    def add_player(self, name, is_bot=False):
                      :
            if self.phase != "LOBBY":
                return None, "Partida já está em andamento."
            if len(self.players) >= 10:
                return None, "Máximo de 10 jogadores."
            clean_name = (name or "Jogador").strip()[:16]
            pid = str(uuid.uuid4())[:8]
            self.players.append({
                "id": pid,
                "name                "name                          "name             "coins": 2,
                "cards": [],
                "alive": True,
            })
            self.log(f"{clean_name} entrou na mesa.")
            return pid, None

    def remove_player(self, pid):
        with self.lock:
            if self.phase != "LOBBY":
                return False, "Só é possível remover no lobby."
            p = self.get_player(pid)
            if p:
                                  for x in self.players if x["id"] != pid]
                self.log(f"{p['name']} saiu da mesa.")
                return True, None
            return False, "Jo            return False, "Jo       et_to_lobby(self):
        with self.lock:
            self.phase = "LOBBY"
            self.deck = []
            self.pending = None
            self.lose_ctx = None
            self.exchange_pool = []
            sel            sel            sel       dline = None
            self.winner_            self.winner_r p in self.players:
                p["coins"] = 2
                p["cards"] = []
                p                p            self.log("Partida reiniciada para o Lobby.")

    def start_game(self, reaction_seconds=12):
                                    if len(self.players) < 2:
                              "Pr                              "Pr             self.reaction_seconds = max(0, min(60, int(reaction_seconds                              "Pr rs)
            copies = 3 if n <= 6 else (4 if n <= 8 else 5)
            self.deck = []
            for c in CHARACTERS:
                self.deck.ex                self.deck.ex   random.shuffle(self.deck)

            for p in self.players:
                p["coins"] = 2
                p["alive"] = True
                p["cards"] = [
                                           ), "revealed": False},
                                              "revealed": False},
                ]

            self.turn_idx = random.randrange(len(self.players))
            self.phase = "TURN_ACTION"
            self.pending = None
            self.lose_ctx = None
            self.exchange_pool = []
            self.passed = set()
            self.deadline = None
            self.winner_id = None
            self.logs = []
            self.log(f"Jogo iniciado ({n} jogadores, {len(self.deck) + n * 2} cartas na Corte).")
            self.log(f"Vez de {self.current_player()['name']}.")
            self.bot_next_act = time.time() + 1.2
            return True, None

    def _set_timer(self):
        self.deadline =        self.deadline =       sec        self.deadline =        self.deadline =       sec        self.deadline =    alive = self.alive_players()
        if len(alive) == 1:
            self.winner_id = alive[0]["id"]
                               OVER"
            self.deadline = None
            self.log(f"🏆 {            self.log(f"🏆 {            self.log(f"🏆 {                    self   def _advance_turn(self):
        if self._check_winner():
            return
        self.pending = None
        self.lose_ctx = None
        self.exchange_pool = []
                                    self.deadline = None
        for _ in range(len(self.players)):
                                   ur                         ye                                   ur                         ye                                e = "TURN_ACTION"
        self.log(f"Vez de {self.current_player()['name']}.")
        self.bot_next_act = time.time(        self.bot_next_act = se_influence(self, target_id, after_ctx):
        target = self.get_player(target_id)
        if not target or not target["alive"]:
            self._after_lose(after_ctx)
            return
        hidden_indices = [i for i, c in enumerate(target["cards"]) if not c["r        hidden_indices = [i for i,ndices) == 1:
            self._apply_lose_card(target, hidden_indices[0], after_ctx)
        else:
            self.lose_ctx = {"player_id": target_id, "after": after_ctx}
            self.phase = "CHOOSE_LO            self.    self.deadline = None
            self.bot_next_act = time.time() + 0.9

    def _apply_    def _apply_    def _apply_    def _apply_    def _card = target["cards"][card_idx]
        card["revealed"] = True
        self.log(f"💀 {target['name']} perdeu {CHAR_NAMES[card['char']]}.")
        if not any(not c["revealed"] for c in target["cards"]):
            target["alive"] = False
            target["coins"] = 0
                                                                                                                            self._after_lose(after_ctx)

    def _after_lose(self, after_ctx):
        kind = af        kind = af        kind = af   EXT_TURN":
                                                                                                                                       ta = ACTION_META[action["type"]]
            target = self.get_player(action["target"]) if action["target"] else None
            if meta["blockers"] and target and target["alive"]:
                self.phase = "BLOCK_WINDOW"
                self.passed = set()
                self._set_timer()
                self.bot_next_act = time.time() + 1.0
            else:
                self._r                self._r       ind == "AFTER_FAILED_BLOCK_CHALLENGE":
            self.log("O bloqueio foi mant            self.log("O bloqueio foi mant            self.log(AFTER_CAUGHT_BLOCK_BLUFF":
            self._resolve_action()

    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def    def  ct["target"] else None
        atype = act["type"]

        if atype == "FOREIGN_AID":
            actor["coins"] += 2
            self.log(f"🪙 {actor['name']} recebeu 2 moedas (Ajuda Externa).")
            self._advance_turn()
        elif atype == "TAX":
            actor["coins"] += 3
            self.log(f"🪙 {actor['name']} recebeu 3 moedas (Duque).")
            self._advance_turn()
        elif atype == "STEAL":
            if target and target["alive"]:
                stolen = min(2, target["coins"])
                target["coins"] -= stolen
                actor["coins"                                  actor["coins"                                  actor["coins"              ")
            self._advance_turn()
        elif atype == "ASSASSINATE":
            if target and target["alive"]:
                self.log(f"🗡️ Assassinato contra {target['name']} concluído!")
                self._trigger_lose_influence(target["id"], {"kind": "NEXT_TURN"})
            else:
                self._advance_turn()
        elif atype == "EXCHANGE":
            drawn = [self.deck.pop() for _ in range(2) if self.deck]
                                                                                          self.exchange_pool = hidd                           .phase = "AMBASSADOR_EXCHANGE"
                                                                        e']                                (Embaixador).")
            self.bot_next_act = time.time() + 1.0

    def _swap_proven_card(self, player, claimed_char):
        for c in player["cards"]:
            if not c["revealed"] and c["char"] == claimed_char:
                self.deck.append(c["char"])
                random.shuffle(self.deck)
                c["char"] = self.deck.pop()
                self.log(f"🔄 {player['name']} provou {CHAR_NAMES[c                self.log(f"🔄 {player['name']} provou {CHAR_NAMES[c              

    def perform_action(self, pid, atype, target_id=None):
        with self.lock:
            if self.phase != "TURN_ACTION":
                return False, "Não é hora de escolher ação."
            actor = self.current_player()
                                                                                                                                                                                  in                                                                                                                       é obrigado a dar um Golpe de Estado!"

            met            met            met            met                if meta["target"]:
                target = self.get_player(target_id)
                if not target or not target["alive"] or target["id"] == pid:
                    return False, "Toque em um jogador vivo na mesa para escolher o alvo."

            if atype == "INCOME":
                actor["coins"] += 1
                self.log(f"🪙 {actor['name']} pegou Renda (+1).")
                self._advance_turn()
                ret                ret         if atype == "COUP":
                if actor["coins"] < 7:
                    return False, "Precisa de 7 moedas para o Golpe."
                actor["coins"] -= 7
                self.log(f"⚔️ {actor['name']} deu Golpe de Estado em {target['name']}!")
                self._trigger_lose_influence(target["id"], {"kind": "NEXT_TURN"})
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
            self.passed = {pid}
                                          
            self._set_timer()

            target_txt = f" em {target['name']}" if target else ""
                                                                        get_txt}.")
            self.bot_next_act = time.time() + 1.0
            return True, None

    def pass_reaction(self, pid):
        with self.lock:
            p = self.get_player(pid)
            if not p or not p["alive"]:
                return False, "Jogador inválido."
            if self.phase == "REACTION_WINDO            if self.phase == "RElf.pending["actor"]:
                    return False, "Aguardando outros jogadores."
                self.passed.add(pid)
                others = {x["id"] for x in self.alive_players() if x["id"] != self.pending["actor"]}
                if others.issubset(self.passed):
                    self._resolve_action()
                return True, None
            elif self.phase == "BLOCK_WINDOW":
                if pid != s                if pid != s                return False, "Apenas o alvo decide."
                self._resolve_action()
                return True, None
            elif self.phase == "BLOCK_REACTION_WINDOW":
                if pid == self.pending["blocker"]:
                    return False, "Aguardando outros jogadores."
                                                                   d"] for x in self.alive_players() if x["id"] != self.pending["blocker"]}
                if others.issubset(self.passed):
                    self.log(f"🛡️ Bloqueio de {self.get_player(self.pending['blocker'])['name']} aceito.")
                    self._advance_turn()
                re                re                rFalse, "Nenhuma reação pendente."

    def block_action(self, pid, claimed_char):
        with self.lock:
            p = self.get_player(pid)
            if not p or not p["alive"]:
                return False, "Jogador invá                return False, "Jogador inváACT                return False, "Jogador invá                return False, "Jogador inváACT                 act = self.pending
            meta = A            meta = A                if claimed_char not in meta["blockers"]:
                return False, "Esse personagem não bloqueia essa ação."
            if act["type"] == "FOREIGN_AID":
                if pid == act["actor"]:
                    return False, "Você não pode bloquear a si mesmo."
            elif pid != act["target"]:
                return False, "Apenas o alvo pode bloquear."

            act["blocker"] = pid
            act["block_char"] = claimed_char
            self.passed = {pid}
            self.phase = "BLOCK_REACTION_WINDOW"
            self._set_timer()
            self.log(f"🛡️ {p['name']} bloqueou com {CHAR_NAMES[claimed_char]}!")
            self.bot_next_act = time.time() + 1.0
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
                self.log(f"⚡ {challenger['name']} contestou {accused['name']} ({CHAR_NAMES[claimed]})!")

                has_it = any((not c["revealed"]) and c["char"] == claimed for c in accused["cards"])
                if has_it:
                    self._swap_proven_card(accused, claimed)
                    self._trigger_lose_influence(challenger["id"], {"kind": "AFTER_FAILED_ACTION_CHALLENGE"})
                else:
                    self.log(f"❌ {accused['name']} estava blefando!")
                    if act["type"] == "ASSASSINATE":
                        accused["coins"] += 3
                        self.log(f"🪙 3 moedas devo                        self.log(                    self._trigger_lose_influence(accused["id"]                        self.l           return True, None

            elif self.phase == "BLOCK_REACTION_WINDOW":
                act = self.pending
                claimed = act["block_char"]
                if pid == act["blocker"]:
                    return False, "Você não pode contestar seu próprio bloqueio."
                accused = self.get_player(act["blocker"])
                                                                                          } ({CHAR_NAMES[claimed]})!")

                has_it = any((not c["revealed"]) and c["char"] == claimed for c in accused["cards"])
                if has_it:
                    self._swap_proven_card(accused, cla                          self._trigger_lose_influence(challenger["id"], {"kind": "AFTER_FAILED_BLOCK_CHALLENGE"})
                else:
                    self.log(f"❌ {accused['name']} blefou no bloqueio!")
                    self._trigger_lose_influence(accused["id"], {"kind": "AFTER_CAUGHT_BLOCK_BLUFF"})
                return True, None

            return False, "Nada para contestar agora."

    def choose_lose_card(self, pid, card_idx):
                                       self.phase != "CHOOSE_LOSE_CARD" or not self.lose_ctx:
                return False, "Não é hora de escolher carta."
            if self.lose_ctx["player_id"] != pid:
                return False, "Não é você quem perde carta."
            p = self.get_player(pid)
            if card_idx < 0 or card_idx >= len(p["cards"]) or p["cards"][card_idx]["revealed"]:
                return False, "Carta inválida."
            self._apply_lose_card(p, card_idx, self.lose_ctx["after"])
            return True, None

    def finish_exchange(self, pid, keep_indices):
        with self.lock:
            if self.phase != "AMBASSADOR_EXCHANGE":
                return False, "Não está em fase de troca."
            actor = self.current_player()
            if not actor or actor["id"] != pid:
                return False, "Não é você quem está trocando."
            hidden_sl            hidden_sl            hidden_sl          t c["revealed"]]
            if len(keep_indices) != len(hidden_slots) or len(set(keep_indices)) != len(hidden_slots):
                return False, f"Escolha exatamente {len(hidden_slots)} carta(s)."
            if any(idx < 0 or idx >= len(self.exchange_poo            if any(idx < 0 or idx >= len(self.exchange_poo    le            if any(idx < 0 or idx > = [self.exchange_pool[i] for i in keep_indices]
            returned = [c for i, c in enumerate(self.exchange_pool) if i not in keep_indices]
            for slot_idx, new_char in zip(hidden_slots, kept):
                actor["cards"][slot_idx]["c                actor["cards"][slot_idx]["c     turned)
            random.shuffle(self.deck)
            self.log(f"🃏 {actor['name']} concluiu a troca.")
            self._advance_tur            self._advance_tur          def tick(self):
        with self.lock:
            now = time.time()
            if self.deadline and now >= self.dea            if self.deadline and now >= self.dea            if self.deadline and now >g("⏱️ Tempo esgotado — ação aceita.")
                    self._resolve_action()
                    return
                elif self.phase == "BLOCK_WINDOW":
                    s                    s                    s                    s                    s                    s                    s                    s                    s                    s              lf.log("⏱️ Tempo esgotado — bloqueio aceito.")
                    self._advance_turn()
                    return

            if now < self.bot_next_act:
                return

            if self.phase == "TURN_ACTION":
                actor = self.                actor = self.       actor and actor["is_bot"]:
                    self._bot_take_turn(actor)
            elif self.phase == "CHOOSE_LOSE_CARD" and self.lose_ctx:
                            _player(self.lose_ctx["player_id"])
                if p and p["is_bot"]:
                    hidden = [i for i, c in enumerate(p["cards"]) if not c["revealed"]]
                    self._apply_lose_card(p, random.choice(hidden), self.lose_ctx["after"])
                            == "AMBASSADOR_EXCHANGE":
                actor = self.current_player()
                if actor and actor["is_bot"]:
                    hidden_slots = [i for i, c in enumerate(actor["cards"]) if not c["revealed"]]
                    picks = list(range(len(self.exchange_pool)))
                    random.shuffle(picks)
                    self.finish_exchange(actor["id"], picks[:len(hidden_slots)])
            elif self.phase in ("REACTION_WINDOW", "BLOCK_WINDOW", "BLOCK_REACTION_WINDOW"):
                self._bot_react()

    def _bot_take_turn(self, bot):
        targets = [p for p in self.alive_players() if p["id"] != bot["id"]]
        target = random.choice(targets)
        my_chars = {c["char"] f        my_chars = {c["char"] f        my_chars = {c["char"] oins"] >= 10:
            atype = "COUP"
            atype = "COUP"
"] f        my_chars = {c["char"] f        my_chars = {c["
                                                                                                   atype = "ASSASSINATE"
        elif "duque" in my_chars and random.random() < 0.7:
            atype = "TAX"
        elif "capitao" in my_chars and any(t["coins"] > 0 for t in targets) and random.random() < 0.65:
            target = random            target = random            target = random        ype            target = random             <             target = random            target = random            target = rand     else:
            atype = "INCOME"

        self.perform_action(bot["id"], atype, target["id"])

    def _bot_react(self):
                                   for b in [p for p in self.alive_players() if p["is_bot"]]:
            bid = b            bid = b            bid = BLOCK_WINDOW" and bid == act["target"]:
                my_chars = {c["char"] for c in b["cards"] if not c["r                my_chars   possible = [c for c in ACTION_META[act["type"]]["blockers"] if c in my_chars]
                                                                                                                               (bid, possible[0] if possible else ACTION_META[act["type"]]["blockers"][0])
                                                                                                                 ase                                                                                                                 ase                                                                                                         le                            ct["type"]]["blockers"] if c in my_chars]
                    if possible or (act["type"] == "ASSASSINATE" and random.random() < 0.3):
                        self.block_action(bid, possible[0] if possible else ACTION_META[act["type"]]["blockers"][0])
                        retu                        retu                        retu                        retu                        retu                        retu                        retu    pa                        retu                        retu                        retu                        retu                        retu                        retu                        retu                self.challenge(bid)
                else:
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
                    "coins": p["coins"],
                    "alive": p["alive"],
                    "cards": cards_view,
                    "is_turn": (self.phase != "LOBBY" and idx == (self.turn_idx % len(self.players))),
                })

                            .0,                            .0,          dline else None
                                                      return {
                "phase": self.phase,
                "players": players_view,
                "deck_count": len(self.deck),
                                       tor["id"] if actor else None,
                "pending": self.pending,
                "lose_player_id": self.lose_c                "lose_player_id": self.lose_c                "lose_player_id": self.losege                "lose_p "A                "lose_player_id": self.lose_c                "lose_player_           "passed": list(self.passed),
                "remaining_time": re                "remaining_time": re onds": self.reaction_seconds,
                "logs": self.logs,
                "winner_id": self.winner_id,
                "                "                "     f get_lan_urls():
    urls = []
    try:
        out = subprocess.check_output(["scutil", "--get", "LocalHostName"], stderr=subprocess.DEVNULL)
        lhn = out.decode().strip()
        if lhn:
            urls.append(f"http://{lhn}.local:{PORT}")
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s = socket.socket(socket.AF_INET, sop = s.getsockname()[0]
        s.close()
        urls.append(f"http://{ip}:{PORT}")
    except Exception:
                                                                                                                                                                                                                                                                                      send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(s    def _read_json(s    def _reaheaders.get("Conten    def _read_json(s    def _read_json(s    def _rea i    def _read_json(s{}    def _reet    defn.    def _read_json(s    def _read_json(s    def _reaheaderpar    def _read_json(s    def _read_json(s    def _reaheaders.get(h

        if path == "/" or path == "/index.html":
                                oi                                oi                                oi                                oi                                oi                                oi                                oi                                oi                                oi                                oi    , "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
                                                                                                                  /"):])
            fpath = os            fpath = os       
            if not os.path.isfile(fpath):
                alt = os.path.join(BASE_DIR, fname)
                if os.path.isfile(alt):
                    fpath = alt
                elif fname == "mesa.jpg":
                    for candidate in ("mesa.jpeg", "mesa.png"):
                        for folder in (ASSETS_DIR, BASE_DIR):
                                                                                                                                                                                                                                                                                                                                                                                                 return
            ext = os.path.splitext(fpath)[1].lower()
            ctype = {
                                                      ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
            }.get(ext, "application/octet-stream")
            with open(fpath, "rb") as f:
                data = f.read()
            self.send_response(200)
                                          ", ctype)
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

        if path == "/api/join":
            pid, err = GAME.add_player(data.get("name"), is_bot=boo            pid, err = GAME.add_player(data.get("nad_json({"ok": not err, "pid": pid, "error": err}, 200 if not err else 400)
            return

        if path == "/api/kick":
                                               et("pid"))
            self._send_json({"ok": ok, "err            self._send_json({"ok": ok,     return

        if path == "/api/start":
            ok, err = GAME.start_game(data.get("reaction_seconds", 12))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

                                             GAME.reset_to_lobby()
            self._send_jso            self._send_jso            self._send_jh == "/api/action":
            ok, err = GAME.perform_action(data.get("pid"), data.get("type            ok, rget_id"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/pass":
            ok, err = GAME.pass_reaction(data.get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/block":
            ok, err = GAME.block_action(data.get("pid"), data.get("char"))
            self._send_j            self._send_j            self._send_j                      self._send_j            self._send_j            self._send_j                   get("pid"))
            self._send_json({"ok": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/lose_card":
            ok, err = GAME.choose_lose_            ok, ed")            ok, err = GAME.choose_lose_            ok, ed")     k": ok, "error": err}, 200 if ok else 400)
            return

        if path == "/api/exchange":
        if path == "/api/exchange":
se_            ok, ed")            ok, err = GAME.choose_lose_  se_            ok, ed")            ok, err = GAME.choose_lose_  se_         return

        self.send_error(404)


if __name__ == "__main__":
    os.makedirs(ASSETS_DIR, exist_ok=True)
    threading.Thread(target=timer_loop, daemon=True).start()
    server = http.server.Threadi    server = http.server.Thread CoupHandler)
    print("\n============================================")
    print("  COUP — Servidor para iPhones")
    print("============================================")
    print(f"Porta: {PORT}")
    for u in LAN_URLS:
        print(f"  -> {u}")
    print("\nCtrl+C para encerrar.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
