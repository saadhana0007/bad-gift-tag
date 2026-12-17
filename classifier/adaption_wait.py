"""Wait for both AutoScientist runs to finish, then download their adapters.

Usage: python -m classifier.adaption_wait   (polls every 2 minutes, gives up after 6 hours)
"""
import time

from classifier.adaption_train import _client, _load_state, download

DONE = {"succeeded", "failed", "cancelled"}


def main() -> None:
    client = _client()
    state = _load_state()
    deadline = time.time() + 6 * 3600
    while time.time() < deadline:
        runs = {h: client.autoscientist.get(s["run_id"]) for h, s in state.items()}
        line = "; ".join(f"[{h}] {r.status} it {r.iterations_completed}/{r.max_iterations}"
                         f" win {r.best_win_rate}" for h, r in runs.items())
        print(time.strftime("%H:%M:%S"), line, flush=True)
        if all(r.status in DONE for r in runs.values()):
            for h, r in runs.items():
                if r.error:
                    print(f"[{h}] error: {r.error}")
            if any(r.status == "succeeded" for r in runs.values()):
                download()
            return
        time.sleep(120)
    print("gave up waiting after 6 hours; runs are still going on Adaption's side")


if __name__ == "__main__":
    main()
