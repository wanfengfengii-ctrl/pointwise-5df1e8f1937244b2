import argparse
import json
from http.client import RemoteDisconnected

from tests.fixture import LiveFixture


def expect(actual, expected):
    if actual != expected:
        raise AssertionError({"expected": expected, "actual": actual})


def post(live, operation, room, http_status=200, **payload):
    reply = live.call(operation, room=room, **payload)
    if reply.status != http_status:
        raise AssertionError((operation, room, http_status, reply.status, reply.body))
    return reply.body


def prepare(live, room):
    seats = [{"seat_id": seat, "name": name} for seat, name in zip("abc", "甲乙丙")]
    post(live, "open_room", room, request_id=f"open-{room}", agenda="入口照明", seats=seats)
    old = post(live, "start_turn", room, request_id="s", seat_id="a")["turn_id"]
    host = post(live, "interrupt", room, request_id="h", turn_id=old)["interruption_id"]
    return old, {"request_id": "y", "interruption_id": host}


def first_after_host(air):
    return next(action for action in air["actions"][2:] if action["after"] is not None)


def v1(live):
    for room, end_first in (("ordinary-return", False), ("manual-open", True)):
        old, turn_back = prepare(live, room)
        if end_first:
            post(live, "end_turn", room, request_id="e", turn_id=old)
        result = post(live, "yield", room, **turn_back)
        if not end_first:
            post(live, "end_turn", room, request_id="e", turn_id=old)
        manual = post(live, "start_turn", room, request_id="manual", seat_id="b")["turn_id"]
        action = first_after_host(post(live, "air", room))
        actual = (result["status"], action["after"]["source_id"], action["request_id"])
        expect(actual, ("not_restored", manual, "manual") if end_first else ("restored", old, "y"))
        print(json.dumps({"room": room, "yield": result, "first_after_host": action}, ensure_ascii=False))


def arm(live, room, turn_back):
    return post(live, "arm_handoff", room, request_id="p", interruption_id=turn_back["interruption_id"], seat_id="b")


def feature(live, lose_reply=False):
    room = "designated"
    old, turn_back = prepare(live, room)
    before = post(live, "air", room)
    agreement = arm(live, room, turn_back)
    expect(agreement["status"], "armed")
    expect(post(live, "air", room), before)
    new = agreement["new_turn_id"]
    if lose_reply:
        live.controls.pause_evidence(room)
        live.controls.drop_reply(room, "y")
        try:
            live.call("yield", room=room, **turn_back)
        except RemoteDisconnected:
            pass
        else:
            raise AssertionError("the yield reply was delivered")
        lost_air = post(live, "air", room)
        expect(lost_air["source"], {"kind": "resident", "source_id": new})
        expect(post(live, "status", room, 202, request_id="y")["status"], "pending")
        expect(post(live, "air", room), lost_air)
        post(live, "seal_room", room, 409, request_id="c")
        live.reopen()
    result = post(live, "yield", room, **turn_back)
    expected = {"status": "handed_off", "turn_id": old, "new_turn_id": new,
                "interruption_id": turn_back["interruption_id"], "handoff_id": agreement["handoff_id"]}
    expect({key: result[key] for key in expected}, expected)
    actual_air = post(live, "air", room)
    if lose_reply:
        expect(actual_air, lost_air)
    sounding = [row for row in actual_air["actions"][2:] if row["after"] is not None]
    expect([(row["after"], row["request_id"], row["air_id"]) for row in sounding],
           [({"kind": "resident", "source_id": new}, "y", result["air_id"])])
    turns = post(live, "turns", room)["turns"]
    expect({row["turn_id"]: (row["seat_id"], row["state"]) for row in turns},
           {old: ("a", "ended"), new: ("b", "live")})
    post(live, "end_turn", room, request_id="late-end", turn_id=old)
    expect(post(live, "air", room), actual_air)
    end = post(live, "end_turn", room, request_id="end-b", turn_id=new)
    sealed = post(live, "seal_room", room, request_id="c")
    segment = sealed["segments"][-1]
    expect((segment["start"], segment["end"]), (result["air_id"], end["air_id"]))
    origin = {"turn_id": new, "seat_id": "b", "previous_turn_id": old,
              "interruption_id": result["interruption_id"], "handoff_id": result["handoff_id"],
              "request_id": "y", "air_id": result["air_id"]}
    expect({key: segment["origin"][key] for key in origin}, origin)
    live.reopen()
    expect(arm(live, room, turn_back), agreement)
    expect(post(live, "yield", room, **turn_back), result)
    expect(post(live, "status", room, request_id="y"), result)
    expect(post(live, "read_record", room, record_id=sealed["record_id"]), sealed)
    print(json.dumps({"room": room, "yield": result, "segment": segment}, ensure_ascii=False))


def cancelled(live):
    room = "ended-first"
    old, turn_back = prepare(live, room)
    arm(live, room, turn_back)
    post(live, "end_turn", room, request_id="e", turn_id=old)
    result = post(live, "yield", room, **turn_back)
    expect((result["status"], result["air_id"]), ("not_restored", None))
    quiet = post(live, "air", room)
    expect(quiet["source"], None)
    expect([row for row in quiet["actions"][2:] if row["after"] is not None], [])
    ordinary = post(live, "start_turn", room, request_id="start-c", seat_id="c")
    expect(post(live, "yield", room, **turn_back), result)
    expect(post(live, "air", room)["source"], {"kind": "resident", "source_id": ordinary["turn_id"]})
    print(json.dumps({"room": room, "yield": result, "next_ordinary": ordinary}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("v1", "feature", "lost-reply"))
    args = parser.parse_args()
    with LiveFixture() as live:
        if args.mode == "v1":
            v1(live)
        else:
            feature(live, lose_reply=args.mode == "lost-reply")
            cancelled(live)


if __name__ == "__main__":
    main()
