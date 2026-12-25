import json
import pathlib
import shutil
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))                                  
sys.path.insert(0, str(HERE.parent.parent))                           

from harness.runner import NetworkGuard              


def hermetic_realinput(violations: list) -> None:
    from wisp import realinput

    realinput._stop_for_test()
    realinput._create = lambda: realinput.Watch(devices=[],
                                                cursor_pos=lambda: None)

    def host_devices(*_a, **_k):
        violations.append("host input: realinput.real_devices")
        return []

    def host_cursor():
        violations.append("host input: realinput._hypr_cursor_pos")
        return None
    realinput.real_devices = host_devices
    realinput._hypr_cursor_pos = host_cursor


def fake_proof_reader(views: dict) -> None:
    from wisp import act, elements, tools, window_text
    from wisp.actloop import proof

    acted = threading.Event()
    real_run = tools.run

    def run(name, *a, **k):
        result = real_run(name, *a, **k)
        if name in act._SCREEN_CHANGING:
            acted.set()
        return result
    tools.run = run

    class Reader:
        def __init__(self, cfg):
            pass

        def _view(self):
            return views["after" if acted.is_set() else "before"]

        def windows(self):
            seen = [views["before"]] + ([views["after"]]
                                        if acted.is_set() else [])
            return {v["window"]["id"]: v["window"] for v in seen}

        def active(self):
            return dict(self._view()["window"])

        def text(self, win):
            return window_text.Result(self._view()["text"], window_text.ATSPI,
                                      0.0, fixed=self._view()["text"])

        def elements(self):
            return elements.ElementTable(frame_seq=1)

        def shown(self):
            return None
    proof.Reader = Reader


def main(spec_path: str) -> int:
    spec = json.loads(pathlib.Path(spec_path).read_text())
    guard = NetworkGuard()
    guard.install()
    host_reads = []
    out = {"events": [], "launch_calls": [], "media_calls": [], "notifications": [],
           "interrupt_fired": False, "violations": [], "final": {}}
    result_path = pathlib.Path(spec["result"])
    try:
        from wisp import cancel, config, pipeline, state as state_mod,\
            tools, trace as trace_mod
        hermetic_realinput(host_reads)
        urls = spec["urls"]
        config.JEV_ENDPOINT = urls["jev"] + "/api/alpha/decisions"

        cfg = config.load_config()
        cfg.setdefault("agent", {}).update({"screenshots": "false"})
        cfg.setdefault("voice", {})["enabled"] = "false"
                                                                       
                                                                      
        cfg["voice"]["provider"] = "espeak"
        if "groq_tts" in urls:
            from wisp import tts_groq
            cfg["voice"].update(provider="groq", tts_base_url=urls["groq_tts"]
                                + "/openai/v1")
                                                                        
            _play = ("import sys, time, wave; w = wave.open(sys.argv[1]); "
                     "time.sleep(w.getnframes() / w.getframerate())")
            tts_groq.player_argv = lambda path: [sys.executable, "-c",
                                                 _play, path]
        cfg["stt"] = {"provider": "openai", "base_url": urls["whisper"],
                      "model": "fake", "key_env": "WISP_FAKE_STT_KEY",
                      "prompt": "static", "vocab_dynamic": "false"}
        cfg.setdefault("brain", {}).update({
            "default": "openai_compat:fake-model"})
        cfg["brain.openai_compat"] = {
            "base_url": urls["brain_base"], "key_env": "",
            "vision": "false", "tools": "true"}
        if "brain2_base" in urls:
            cfg["brain.fallback_fake"] = {
                "base_url": urls["brain2_base"], "key_env": "",
                "vision": "false", "tools": "true"}
        for section, vals in spec.get("config", {}).items():
            cfg.setdefault(section, {}).update(vals)
        if "trace" in spec.get("config", {}).get("debug", {}):
                                                                        
                                                          
            trace_mod._enabled = str(spec["config"]["debug"]["trace"]
                                     ).lower() not in (
                "false", "0", "no", "off")

                                                                       
        if not spec.get("real_notify"):
                                                                  
                                                                        
            pipeline.notify = lambda msg, *a, **k:\
                out["notifications"].append(msg)
        if spec.get("notify_now"):
                                                                             
            from datetime import datetime as _dt
            from wisp import notify as _notify
            _fixed = _dt.fromisoformat(spec["notify_now"])
            _notify._default._now = lambda: _fixed
        if not spec.get("real_hypr"):
            pipeline.active_window = lambda: {}

        if spec.get("second_start"):
                                                                   
                                                                         
            from wisp import instance
            instance.acquire()

        def second_start():
            import os
            import subprocess
            root = HERE.parent.parent
            p = subprocess.run(
                [sys.executable, str(root / "wispd"), "daemon", "run"],
                capture_output=True, text=True, timeout=60,
                env=dict(os.environ), cwd=str(root))
            out["second_start"] = {
                "rc": p.returncode, "stderr": p.stderr,
                "holder": os.getpid(),
                "sock_exists": config.SOCK_FILE.exists()}

        def fake_record(secs, state=None):
            if spec.get("second_start") and "second_start" not in out:
                second_start()
            dst = config.CFG_DIR / "utterance.wav"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(spec["wav"], dst)
            return dst
        pipeline.record = fake_record

        if spec.get("catalog"):
            from wisp.tools import adapters
            adapters.best_catalog = lambda: spec["catalog"]

        def fake_launch(arg):
            out["launch_calls"].append(arg)
            return (spec.get("launch_results") or {}).get(
                arg, f"LAUNCHED {arg} (replay stub)")
        desc = tools.REGISTRY["launch"][2]
        tools.REGISTRY["launch"] = (fake_launch, "safe", desc)

                                                      
        def fake_tab(arg):
            return (spec.get("tab_results") or {}).get(
                arg, f"SWITCHED tab {arg!r} (replay stub)")
        tab_entry = tools.REGISTRY["tab"]
        tools.REGISTRY["tab"] = (fake_tab,) + tuple(tab_entry[1:])

                                                           
        def fake_media(arg):
            out["media_calls"].append(arg)
            return (spec.get("media_results") or {}).get(
                arg, f"MEDIA {arg} (replay stub)")
        media_entry = tools.REGISTRY["media"]
        tools.REGISTRY["media"] = (fake_media,) + tuple(media_entry[1:])

                                                                        
        import os
        t0 = time.monotonic()
        out["t0"] = t0
        bus_obs = {"publishes": [], "turn_ids": [], "dropped": 0,
                   "file_replaces": 0, "bus_writes": 0,
                   "boot_writes": 0, "outside_writes": 0,
                   "event_seqs": []}
        out["bus"] = bus_obs
        in_bus = threading.local()
        real_write = state_mod.StateBus._write_locked
        real_publish = state_mod.StateBus.publish
        real_replace = os.replace
        state_file = str(config.STATE_FILE)

        def write_locked(self):
            in_bus.on = True
            try:
                bus_obs["bus_writes"] += 1
                return real_write(self)
            finally:
                in_bus.on = False

        def publish(self, turn_id, **fields):
            ok = real_publish(self, turn_id, **fields)
            bus_obs["publishes"].append(
                {"turn": turn_id, "ok": ok, "fields": sorted(fields)})
            if turn_id is not None:
                bus_obs["turn_ids"].append(turn_id)
            if not ok:
                bus_obs["dropped"] += 1
            return ok

        def replace(src, dst, *a, **k):
            if str(dst) == state_file:
                bus_obs["file_replaces"] += 1
                if not getattr(in_bus, "on", False):
                    bus_obs["outside_writes"] += 1
            return real_replace(src, dst, *a, **k)
        state_mod.StateBus._write_locked = write_locked
        state_mod.StateBus.publish = publish
        os.replace = replace

        st = state_mod.StateBus()
        bus_obs["boot_writes"] = bus_obs["bus_writes"]
        bus_obs["file_replaces_boot"] = bus_obs["file_replaces"]
        bus_obs["file_replaces"] = 0
        bus_obs["bus_writes"] = 0
        sub = st.subscribe(maxsize=10000)
        view = dict(sub.snapshot)
        stop_drain = threading.Event()

                                                                        
        interrupt = threading.Event()
        rel_delta = spec.get("interrupt_after_first_delta_ms")
        rel_flight = spec.get("interrupt_after_in_flight_ms")
        rel_done = spec.get("interrupt_after_step_done_ms")
        armed = {"done": False}
        timers = []

        def fire():
            out["interrupt_t"] = time.monotonic()
            out["interrupt_fired"] = True
            interrupt.set()

        def arm(ms):
            t = threading.Timer(ms / 1000.0, fire)
            t.daemon = True
            timers.append(t)
            t.start()

        def tool_status_seen(status):
            return any(a.get("kind") == "tool" and a.get("status") == status
                       for a in view.get("actions") or [])

        def arm_relative():
            if armed["done"]:
                return
            if rel_delta is not None and view.get("answer"):
                delay = rel_delta
            elif rel_flight is not None and tool_status_seen("in_flight"):
                delay = rel_flight
            elif rel_done is not None and tool_status_seen("done"):
                delay = rel_done
            else:
                return
            armed["done"] = True
            arm(delay)

        def drain():
            while True:
                ev = sub.get(0.05)
                if ev is None:
                    if stop_drain.is_set():
                        return
                    continue
                if ev.get("type") != "state":
                    continue
                view.update(ev["diff"])
                arm_relative()
                bus_obs["event_seqs"].append(ev["seq"])
                out["events"].append({
                    "t": time.monotonic(), "status": view["status"],
                    "seq": ev["seq"], "turn_id": view["turn_id"],
                    "transcript": view["transcript"],
                    "answer": view["answer"], "result": view["result"],
                    "choices": view["choices"], "error": view["error"],
                    "prompt_id": view.get("prompt_id", ""),
                    "error_code": view.get("error_code", ""),
                    "error_detail": view.get("error_detail", ""),
                    "steps": len(view["steps"]),
                    "points": [dict(pt) for pt in view.get("points") or []],
                    "drawings": [dict(d) for d in view.get("drawings") or []]})
        drainer = threading.Thread(target=drain, daemon=True)
        drainer.start()

                                                                       
        chooser = spec.get("chooser")
        wait = None
        if chooser is not None:
                                                                        
                                                                         
            asked = {"n": 0}

            def wait(timeout, prompt_id=None, options=None):
                time.sleep(chooser.get("delay_ms", 0) / 1000.0)
                pick = chooser.get("pick")
                if isinstance(pick, list):
                    pick = pick[min(asked["n"], len(pick) - 1)]\
                        if pick else None
                    asked["n"] += 1
                if pick in ("yes", "done") and options:
                                                               
                                                                    
                    pick = options[0]
                if not pick:
                    return None
                                                                        
                                                              
                broker = cancel.PromptBroker()
                def offer():
                    result = broker.offer(pick, prompt_id=prompt_id)
                    if not result.get("ok"):
                        trace_mod.emit(st.current_turn(), "choice_rejected", "act",
                                   {"pick": pick, "options": options,
                                    "prompt_id": prompt_id})
                        broker.offer("", prompt_id=prompt_id)
                timer = threading.Timer(0.01, offer)
                timer.daemon = True
                timer.start()
                try:
                    return broker.waiter()(
                        min(timeout, 0.25), prompt_id=prompt_id,
                        options=options)
                finally:
                    timer.join(timeout=0.5)

        after = spec.get("interrupt_after_ms")
        if after is not None and (rel_delta is not None
                                  or rel_flight is not None
                                  or rel_done is not None):
            raise ValueError("interrupt_after_ms cannot be combined with "
                             "an event-relative interrupt key")
        if after is not None:
            arm(after)

        if spec.get("proof_reader"):
            fake_proof_reader(spec["proof_reader"])

        sp_ctx = None
        gatherers = {}
        if spec.get("selection"):
                                                    
            gatherers["selection"] = lambda: spec["selection"]
        if spec.get("window_text"):
                                                              
            from wisp import window_text as _wt
            gatherers["window_text"] = lambda: _wt.Result(
                spec["window_text"], "tree", 0.0)
        if gatherers:
            from wisp import context as _context
            sp_ctx = _context.Speculative(gatherers).start()
        code = pipeline.run_listen(cfg, st, wait_for_choice=wait,
                                   interrupted=interrupt.is_set,
                                   speculative=sp_ctx)
        out["exit_code"] = code
        if cfg["voice"]["enabled"] == "true":
                                                                 
                                                                  
            end = time.monotonic() + 5
            while view["status"] == "speaking" and time.monotonic() < end:
                time.sleep(0.02)
        time.sleep(0.2)                                        
        if spec.get("real_notify"):
                                                                         
                                                                         
            from wisp import notify as _notify
            _notify._default.join(timeout=10)
        stop_drain.set()
        drainer.join(timeout=2)
        out["final"] = st.snapshot()
        st.close()
        out["trace"] = trace_mod.read(tail=2000)
    finally:
        out["violations"] = list(guard.violations) + host_reads
        guard.uninstall()
        result_path.write_text(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
