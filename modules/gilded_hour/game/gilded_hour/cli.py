"""The Gilded Hour - M0 text playtester. python3 -m gilded_hour.cli --new"""
import argparse
import sys
from pathlib import Path

from .engine import GameEngine, STANCE_LABEL

STATE_DIR = Path(__file__).resolve().parent.parent / "state"


def girl_line(g, i=None, fee=None):
    a = g["appearance"]
    label = ("%d. " % (i + 1)) if i is not None else ""
    f = ("  [hire fee: %d]" % fee) if fee is not None else ""
    return ("%s%s, %d - %s, %s, %s %s hair, %s, %s face, %s  (skill %d, energy %d, spirit %d)"
            % (label, g["name"], a["age"], ", ".join(a["body"]), a.get("height", "average"),
               a["chest"], a["hair"],
               a["heritage"], a["face"], "/".join(a["marks"]) or "no marks",
               g["skill"], g["energy"], g["spirit"])) + f


def show_status(e):
    st = e.state
    hot = ", ".join("%s=%s" % (h["dim"], h["value"]) for h in st["hot"])
    print("\n=== THE GILDED HOUR ===")
    print("Night %d | Cash $%d | Rep %d | Prestige %d/%d%s | Staff %d/%d | Talks left %d"
          % (st["day"], st["cash"], st["rep"], st["prestige"], e.MAX_PRESTIGE,
             " | RESTORED - YOU WIN (keep playing)" if st["won"] else "",
             len(st["staff"]), e.staff_cap(), e.TALKS_PER_EVENING - st["talks_used"]))
    print("This week's demand: " + hot)
    if st["day"] % 7 == 0:
        print("** Bills due tonight: $%d upkeep + wages owed **" % (e.UPKEEP_BASE * st["prestige"]))


def show_staff(e):
    for i, g in enumerate(e.state["staff"]):
        print(girl_line(g, i))
        print("   traits: %s | gift taste: %s | wages owed: $%d" % (", ".join(g["traits"]), g["gift_taste"], g["wages_owed"]))


def show_market(e):
    for i, g in enumerate(e.state["market"]):
        print(girl_line(g, i, e.hire_fee(g)))


def show_clients(e):
    for c in e.state["clients"]:
        print("%d. %s (%s) - budget $%d - wants: %s - tastes: %s %s"
              % (c["id"], c["name"], c["type"], c["budget"], ", ".join(c["tags"]), c["taste_dim"], c["taste_value"]))


def show_services(e):
    for i, s in enumerate(e.data["services"]["services"]):
        print("%2d. %-34s $%3d  (energy %d)  [%s]" % (i, s["name"], s["price"], s["energy"], ", ".join(s["tags"])))


def show_bookings(e):
    if not e.state["bookings"]:
        print("No bookings tonight.")
    for i, b in enumerate(e.state["bookings"]):
        print("%d. %s -> %s (client %s)" % (i, b["girl"], b["service"], b["client"]))


def show_stances(e, first):
    g = e._find_staff(first)
    print("%s stances:" % g["name"])
    for t, v in sorted(g["stances"].items()):
        print("  %-15s %s" % (t, STANCE_LABEL[v]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", action="store_true", help="start a new game")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--state-dir", default=str(STATE_DIR))
    args = ap.parse_args()
    if args.new:
        e = GameEngine(state_dir=args.state_dir)
        e.new_game(seed=args.seed)
        print("You have inherited the House. Two women work for you. Make it glorious.")
    else:
        e = GameEngine.load(args.state_dir)
    help_text = """
commands:
  status | staff | market | clients | services | bookings | stances <name>
  reroll <0|1>          reroll a starting girl (preview nights only)
  hire <n>              hire market candidate n (pays fee)
  book <name> <svc#> <client#>
  unbook <n>
  talk <name> [option]   one talk per night - choose WHO and WHAT
  advance               resolve the evening, next night
  save | quit
"""
    print(help_text)
    while True:
        try:
            line = input("gilded> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        parts = line.split()
        cmd, rest = parts[0], parts[1:]
        try:
            if cmd == "quit":
                break
            elif cmd == "status":
                show_status(e)
            elif cmd == "staff":
                show_staff(e)
            elif cmd == "market":
                show_market(e)
            elif cmd == "clients":
                show_clients(e)
            elif cmd == "services":
                show_services(e)
            elif cmd == "bookings":
                show_bookings(e)
            elif cmd == "stances":
                show_stances(e, rest[0])
            elif cmd == "help":
                print(help_text)
            elif cmd == "reroll":
                g = e.reroll_starting(int(rest[0]))
                print(girl_line(g))
            elif cmd == "hire":
                fee = e.hire(int(rest[0]))
                print("Hired for $%d. Welcome to the House." % fee)
            elif cmd == "book":
                svcs = e.data["services"]["services"]
                e.book(rest[0], svcs[int(rest[1])]["id"], int(rest[2]))
                print("Booked.")
            elif cmd == "unbook":
                e.unbook(int(rest[0]))
                print("Removed.")
            elif cmd == "talk":
                opt = rest[1] if len(rest) > 1 else "small_talk"
                r = e.talk(rest[0], opt)
                print("%s seems %s. (spirit %+d, rapport %d, stage: %s)"
                      % (rest[0], "lighter" if r["delta"] > 0 else "colder", r["delta"], r["rapport"], r["stage"]))
            elif cmd == "advance":
                results = e.advance_evening()
                if not results:
                    print("A quiet night. The House creaks.")
                for r in results:
                    print("%-14s | %-30s | %-9s | $%d to the house ($%d owed in wages)"
                          % (r["girl"], r["service"], r["outcome"], r["house"], r["owed"]))
                show_status(e)
            elif cmd == "save":
                e.save()
                print("Saved.")
            else:
                print("Unknown command. Type help.")
        except ValueError as ex:
            print("NO: %s" % ex)


if __name__ == "__main__":
    main()
