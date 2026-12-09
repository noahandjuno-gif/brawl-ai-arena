#!/usr/bin/env python3
"""Tournament host, live JSON protocol, and baseline training tools."""
import argparse
import importlib
import json
import os
import random
import secrets
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engine as e
import policy as p


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def connect(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("比赛数据库不存在。先运行 live-new。")
    return sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=15)


def fetch(db):
    row = db.execute("SELECT payload FROM arena WHERE id=1").fetchone()
    if not row:
        raise ValueError("比赛数据库为空。")
    state = json.loads(row[0])
    if state.get("protocol") != getattr(e,"PROTOCOL",1):
        raise ValueError("比赛数据库和当前入口的引擎版本不符。")
    return state


def live_new(args):
    target = Path(args.db)
    # Refuse overwrites so an existing match cannot be erased accidentally.
    with target.open("xb"):
        pass
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("CREATE TABLE arena (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        state = e.make_match(args.map, args.seed, args.first)
        db.execute("INSERT INTO arena VALUES (1, ?)", (encode(state),))
    show({"db": str(target.resolve()), "map": args.map, "first": state["first"], "revision": 0})


def transact(file, side, build_packet):
    with closing(connect(file)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = fetch(db)
        packet = build_packet(state)
        e.submit(state, side, packet)
        db.execute("UPDATE arena SET payload=? WHERE id=1", (encode(state),))
    return {
        "accepted": True, "revision": state["revision"], "phase": state["phase"],
        "round": state["round"], "waiting_for_other_side": side in state["pending"],
        **({"result": e.finish_summary(state)} if state["phase"] == "finished" else {}),
    }


def read_state(args):
    with closing(connect(args.db)) as db:
        show(e.observation(fetch(db), args.side))


def live_submit(args):
    packet = json.loads(Path(args.packet).read_text(encoding="utf-8")) if args.packet else json.load(sys.stdin)
    show(transact(args.db, args.side, lambda _: packet))


def live_auto(args):
    profile = p.load(args.policy)
    show(transact(args.db, args.side, lambda state: p.decision(state, args.side, profile)))


def rules_data():
    if hasattr(e, "rules_data"):
        return e.rules_data()
    special = {
        "shield": "自身本回合额外抵消4伤害，无需目标。",
        "pierce": "直射敌人6伤害，需要视线。",
        "burst": "选择一个可通行格子，视线内释放，对距落点不超过1的敌人各造成3伤害。",
        "arc": "选择一个可通行格子，可越墙，对距落点不超过1的敌人各造成4伤害。",
        "heal": "对视线内的己方目标恢复5生命，可选自己。",
        "dash": "直线移动1到2格，受到起始占位和移动路径限制。",
        "ward": "视线内的己方目标本回合额外抵消4伤害，可选自己。",
    }
    return {
        "protocol": 1, "goal": e.GOAL, "round_limit": e.LIMIT,
        "maps": {k: {"name": name, "grid": grid} for k, (name, grid) in e.MAPS.items()},
        "roster": {k: dict(zip(("name","hp","range","damage","skill_range","skill"), spec))
                   for k, spec in e.ROSTER.items()}, "skills": special,
        "active_turn_order": "先手禁、后手禁；先、后、后、先、先、后。",
        "coach_packet": {"revision": 0, "hero": "edgar"},
        "player_packet": {"revision": 8, "actions": {"A0": {"op": "move", "target": [2,1]}, "A1": {"op": "guard"}}},
    }


def rules(_):
    show(rules_data())


def narrator(state, round_no):
    if hasattr(e, "narrate"):
        return e.narrate(state, round_no)
    n = len(state["turns"])
    if round_no < 0 or round_no > n:
        raise ValueError(f"回放回合必须在 0 到 {n} 之间。")
    frame = state["turns"][round_no-1] if round_no else None
    units = frame["units"] if frame else state.get("initial", {})
    grid = [list(row.replace("A", ".").replace("B", ".")) for row in e.field(state)]
    if frame:
        x,y=frame["charged_zone"]
        grid[y][x]="*"
    for key, unit in units.items():
        if unit["hp"]:
            x,y=unit["pos"]
            grid[y][x]=key
    print(e.MAPS[state["map"]][0] + f" · {state['phase']} · 已结算 {round_no} 回合")
    scores=frame["score"] if frame else {"A":0,"B":0}
    print(f"A {scores['A']} : {scores['B']} B   + 据点  * 加倍据点  # 墙  : 掩体")
    print("   " + " ".join(f"{x:>2d}" for x in range(len(grid[0]))))
    for row, values in enumerate(grid):
        print(f"{row:>2} " + " ".join(f"{x:>2}" for x in values))
    for side in e.SIDES:
        heroes = " / ".join(f"{uid} {e.ROSTER[unit['hero']][0]} {unit['hp']}HP"
                            for uid, unit in units.items() if uid[0]==side)
        if not heroes:
            heroes = " / ".join(e.ROSTER[x][0] for x in state["picks"][side]) or "未选"
        print(f"{side}  {heroes}")
    if frame and frame["events"]:
        print("本回合事件 " + encode(frame["events"]))
    if state["phase"]=="finished":
        result=e.finish_summary(state)
        print("赛果 " + encode({"winner":result["winner"],"league_points":result["league_points"]}))


def view(args):
    if args.db:
        with closing(connect(args.db)) as db:
            state=fetch(db)
    else:
        state=json.loads(Path(args.replay).read_text(encoding="utf-8"))
        if state.get("protocol") != getattr(e,"PROTOCOL",1):
            raise ValueError("回放与当前入口的引擎版本不符。")
    narrator(state, len(state["turns"]) if args.round is None else args.round)


def export(args):
    with closing(connect(args.db)) as db:
        state=fetch(db)
    state["pending"]={}
    write_json(args.out,state)
    show({"replay":str(Path(args.out).resolve()),"rounds":len(state["turns"])})


def team_label(spec, profile=None):
    if isinstance(profile, dict) and profile.get("name"):
        return str(profile["name"])
    s = str(spec)
    style_names = {"balanced": "均衡基线", "pressure": "压制基线", "control": "控场基线", "builtin": "内置战队", "builtin_team": "内置战队"}
    if s in style_names:
        return style_names[s]
    path = Path(s)
    if path.stem in ("champion", "team", "profile", "best", "bot") and path.parent.name:
        return path.parent.name
    return path.stem or s


def play(args):
    pa,pb=p.load(args.a),p.load(args.b)
    state=p.run_match(args.map,args.seed,{"A":pa,"B":pb},args.first)
    state["team_names"]={"A":team_label(args.a,pa),"B":team_label(args.b,pb)}
    if args.replay:
        write_json(args.replay,state)
    show(e.finish_summary(state))


def map_pool(mode):
    return [key for key,value in e.MAPS.items() if mode in (None,"all") or value["mode"]==mode]


def series(args):
    players={"X":p.load(args.a),"Y":p.load(args.b)}
    labels={"X":team_label(args.a,players["X"]),"Y":team_label(args.b,players["Y"])}
    match_count=args.pairs*2
    directory=Path(args.out)
    directory.mkdir(parents=True,exist_ok=False)
    standings={key: {"wins":0,"losses":0,"draws":0,"points":0} for key in players}
    schedule=map_pool(getattr(args,"mode",None))
    schedule_offset=args.seed % len(schedule)
    results=[]
    for i in range(match_count):
        team=("X","Y") if i%2==0 else ("Y","X")
        pair=i//2
        game_seed=e.seed_for(args.seed,"tournament",pair)
        map_id=schedule[(schedule_offset+pair)%len(schedule)]
        state=p.run_match(map_id,game_seed,dict(zip(e.SIDES,(players[team[0]],players[team[1]]))))
        state["team_names"]={"A":labels[team[0]],"B":labels[team[1]]}
        outcome=e.finish_summary(state)
        outcome["teams"]=dict(zip(e.SIDES,team))
        for side, name in zip(e.SIDES,team):
            result="draws" if outcome["winner"] is None else "wins" if side==outcome["winner"] else "losses"
            standings[name][result] += 1
            standings[name]["points"] += outcome["league_points"][side]
        results.append(outcome)
        write_json(directory/f"replay-{i+1:02}.json",state)
    report={"teams":{"X":str(args.a),"Y":str(args.b)},"standings":standings,"matches":results}
    write_json(directory/"standings.json",report)
    show(report)


def pick_bo7_maps(seed, sets, mode, explicit_maps=None):
    if explicit_maps:
        chosen=[m.strip() for m in explicit_maps.split(",") if m.strip()]
        for m in chosen:
            if m not in e.MAPS:
                raise ValueError(f"未知地图：{m}")
        if len(chosen)<sets:
            raise ValueError(f"--maps 至少需要提供 {sets} 张地图。")
        return chosen[:sets]
    sample_val=next(iter(e.MAPS.values()))
    if not isinstance(sample_val,dict):
        keys=list(e.MAPS)
        offset=seed%len(keys)
        return [keys[(offset+i)%len(keys)] for i in range(sets)]
    if mode and mode!="all":
        pool=map_pool(mode)
        rng=random.Random(e.seed_for(seed,"bo7-pool",0))
        rng.shuffle(pool)
        return [pool[i%len(pool)] for i in range(sets)]
    core_order=["gemGrab","brawlBall","hotZone","heist","knockout","bounty"]
    chosen=[]
    used=set()
    for i in range(sets):
        target_mode=core_order[i%len(core_order)]
        ranked=[k for k,v in e.MAPS.items() if v.get("mode")==target_mode and v.get("ranked") and k not in used]
        pool=ranked or [k for k,v in e.MAPS.items() if v.get("mode")==target_mode and k not in used] or list(e.MAPS)
        pick=pool[e.seed_for(seed,"bo7-map",i)%len(pool)]
        chosen.append(pick)
        used.add(pick)
    return chosen


def bo7(args):
    players={"X":p.load(args.a),"Y":p.load(args.b)}
    labels={"X":team_label(args.a,players["X"]),"Y":team_label(args.b,players["Y"])}
    directory=Path(args.out)
    directory.mkdir(parents=True,exist_ok=False)
    sets_total=args.sets
    games_per_set=args.set_games
    need_sets=sets_total//2+1
    need_games=games_per_set//2+1
    maps=pick_bo7_maps(args.seed,sets_total,getattr(args,"mode","all"),getattr(args,"maps",None))
    set_wins={"X":0,"Y":0}
    game_wins={"X":0,"Y":0}
    total_kills={"X":0,"Y":0}
    set_records=[]
    for s_idx,map_id in enumerate(maps):
        if max(set_wins.values())>=need_sets:
            break
        sw={"X":0,"Y":0}
        games=[]
        g_idx=0
        while max(sw.values())<need_games and g_idx<games_per_set:
            g_idx+=1
            # Game 1: X=A, Game 2: Y=A, Game 3+: alternate by set index
            if g_idx==1:
                order=("X","Y")
            elif g_idx==2:
                order=("Y","X")
            else:
                order=("X","Y") if s_idx%2==0 else ("Y","X")
            outcome=state=None
            winner_team=None
            for retry in range(4):
                game_seed=e.seed_for(args.seed,f"bo7-s{s_idx}-g{g_idx}",retry)
                state=p.run_match(map_id,game_seed,{"A":players[order[0]],"B":players[order[1]]},first="A")
                outcome=e.finish_summary(state)
                if outcome["winner"] is not None:
                    winner_team=order[0] if outcome["winner"]=="A" else order[1]
                    break
            if winner_team is None:
                # Final deterministic tiebreak on kills -> score -> A
                ka,kb=outcome["kills"]["A"],outcome["kills"]["B"]
                sa,sb=outcome["score"]["A"],outcome["score"]["B"]
                winner_team=order[0] if (sa,ka)>=(sb,kb) else order[1]
            sw[winner_team]+=1
            game_wins[winner_team]+=1
            total_kills[order[0]]+=outcome["kills"]["A"]
            total_kills[order[1]]+=outcome["kills"]["B"]
            replay_name=f"set-{s_idx+1:02}-game-{g_idx:02}-{map_id}.json"
            state["team_names"]={"A":labels[order[0]],"B":labels[order[1]]}
            write_json(directory/replay_name,state)
            games.append({
                "game":g_idx,"teams":{"A":order[0],"B":order[1]},
                "winner":winner_team,"reason":outcome["reason"],
                "score":{order[0]:outcome["score"]["A"],order[1]:outcome["score"]["B"]},
                "kills":{order[0]:outcome["kills"]["A"],order[1]:outcome["kills"]["B"]},
                "replay":replay_name,
            })
        set_winner="X" if sw["X"]>sw["Y"] else "Y"
        set_wins[set_winner]+=1
        map_info=e.MAPS[map_id]
        set_records.append({
            "set":s_idx+1,"map":map_id,
            "map_name":map_info["name"] if isinstance(map_info,dict) else map_info[0],
            "mode":map_info.get("modeCn",map_info.get("mode")) if isinstance(map_info,dict) else "grid",
            "winner":set_winner,"set_score":sw,"games":games,
        })
    match_winner="X" if set_wins["X"]>set_wins["Y"] else "Y"
    report={
        "format":f"BO{sets_total} (per-map BO{games_per_set})",
        "seed":args.seed,
        "teams":{"X":str(args.a),"Y":str(args.b)},
        "winner":match_winner,
        "series_score":set_wins,
        "game_wins":game_wins,
        "total_kills":total_kills,
        "league_points":{"X":3 if match_winner=="X" else 0,"Y":3 if match_winner=="Y" else 0},
        "sets":set_records,
    }
    write_json(directory/"bo7-result.json",report)
    show(report)


def coach_report_cmd(args):
    if not hasattr(p,"coach_report"):
        raise ValueError("当前引擎不支持 coach-report。")
    profile=p.load(args.policy)
    report=p.coach_report(profile,map_id=args.map,mode=args.mode,top_n=args.top)
    if args.out:
        write_json(args.out,report)
    show(report)


def _resolve_hero_list(raw):
    if not raw:
        return []
    by_name={v["name"]:k for k,v in e.ROSTER.items()}
    by_en={v["en"].lower():k for k,v in e.ROSTER.items()}
    out=[]
    for token in raw.split(","):
        t=token.strip()
        if not t:
            continue
        hid=t if t in e.ROSTER else by_name.get(t) or by_en.get(t.lower())
        if not hid:
            raise ValueError(f"未识别英雄：{t}")
        out.append(hid)
    return out


def bp_cmd(args):
    if not hasattr(p,"recommend_bp"):
        raise ValueError("当前引擎不支持动态 bp。")
    profile=p.load(args.policy)
    bans=_resolve_hero_list(args.bans)
    ours=_resolve_hero_list(args.ours)
    enemy=_resolve_hero_list(args.enemy)
    if not args.interactive:
        show(p.recommend_bp(profile,args.map,bans=bans,ours=ours,enemy=enemy,action=args.action,top_n=args.top))
        return
    print(f"=== 动态 BP 实时教练｜{e.MAPS[args.map]['name']} ({e.MAPS[args.map]['modeCn']}) ===")
    print("输入指令：ban <英雄> / our <英雄> / enemy <英雄> / undo / quit（支持中文名或英文 ID）")
    history=[]
    while True:
        action="ban" if len(bans)<2 else "pick"
        rec=p.recommend_bp(profile,args.map,bans=bans,ours=ours,enemy=enemy,action=action,top_n=args.top)
        print(f"\n当前已禁：{[e.ROSTER[h]['name'] for h in bans]} | 己方：{[e.ROSTER[h]['name'] for h in ours]} | 敌方：{[e.ROSTER[h]['name'] for h in enemy]}")
        print(f"推荐下一步（{'禁用 Ban' if action=='ban' else '选人 Pick'}）：")
        for i,row in enumerate(rec["recommendations"],1):
            print(f"  {i}. {row['name']} ({row['hero']}, {row['role']})  分:{row['score']}  理由:{' / '.join(row['reasons'])}")
        try:
            line=input("BP> ").strip()
        except EOFError:
            break
        if not line or line in ("quit","exit","q"):
            break
        if line=="undo" and history:
            kind,hid=history.pop()
            (bans if kind=="ban" else ours if kind=="our" else enemy).remove(hid)
            continue
        parts=line.split(None,1)
        if len(parts)!=2 or parts[0] not in ("ban","our","enemy"):
            print("格式：ban 英雄 / our 英雄 / enemy 英雄 / undo / quit")
            continue
        try:
            hids=_resolve_hero_list(parts[1])
            for hid in hids:
                (bans if parts[0]=="ban" else ours if parts[0]=="our" else enemy).append(hid)
                history.append((parts[0],hid))
        except ValueError as exc:
            print(exc)


_WORKER_E = None
_WORKER_P = None


def _init_worker(engine_name, policy_name):
    global _WORKER_E, _WORKER_P
    _WORKER_E = importlib.import_module(engine_name)
    _WORKER_P = importlib.import_module(policy_name)


def _run_eval_task(task):
    profile, seed, map_id, side, style = task
    opponent = _WORKER_P.baseline(style)
    play_fn = getattr(_WORKER_P, "run_match_fast", _WORKER_P.run_match)
    state = play_fn(map_id, seed, {side: profile, _WORKER_E.other(side): opponent})
    return _WORKER_E.finish_summary(state)


def training_game(policy, seed, map_id, side, style):
    opponent=p.baseline(style)
    play_training=getattr(p,"run_match_fast",p.run_match)
    state=play_training(map_id,seed,{side:policy,e.other(side):opponent})
    return e.finish_summary(state)


def schedule(seed, label, pairs, offset=0, mode=None):
    maps=map_pool(mode)
    styles=list(p.STYLES)
    for index in range(pairs):
        slot=index+offset
        game_seed=e.seed_for(seed,label,slot)
        style=styles[slot%len(styles)]
        for side in e.SIDES:
            yield (game_seed,maps[slot%len(maps)],side,style)


def grade(summary, side):
    # Games won take precedence, with control margin as a bounded tie-breaker.
    won=1 if summary["winner"]==side else -1 if summary["winner"] else 0
    delta=summary["score"][side]-summary["score"][e.other(side)]
    return 100*won + max(-24,min(24,delta))


def bench(args):
    profile=p.load(args.policy)
    workers=max(1,getattr(args,"workers",os.cpu_count() or 1))
    slots=list(schedule(args.seed,"benchmark",args.pairs,mode=getattr(args,"mode",None)))
    if workers>1 and len(slots)>1:
        tasks=[(profile,seed,map_id,side,style) for seed,map_id,side,style in slots]
        with ProcessPoolExecutor(max_workers=min(workers,len(tasks)),initializer=_init_worker,initargs=(e.__name__,p.__name__)) as pool:
            outcomes=list(pool.map(_run_eval_task,tasks))
        records=[{"side":side,"opponent":style,**result} for (_,_,side,style),result in zip(slots,outcomes)]
    else:
        records=[]
        for seed, map_id, side, style in slots:
            result=training_game(profile,seed,map_id,side,style)
            records.append({"side":side,"opponent":style,**result})
    summary={
        "games":len(records), "wins":sum(x["winner"]==x["side"] for x in records),
        "draws":sum(x["winner"] is None for x in records),
        "league_points":sum(x["league_points"][x["side"]] for x in records),
        "results":records,
    }
    if args.out:
        write_json(args.out,summary)
    show(summary)


def train(args):
    start=time.monotonic()
    directory=Path(args.out)
    directory.mkdir(parents=True,exist_ok=False)
    rng=random.Random(args.seed)
    current=p.load(args.initial)
    champion_file=directory/"policy.json"
    write_json(champion_file,current)
    workers=max(1,getattr(args,"workers",os.cpu_count() or 1))
    target_games=getattr(args,"games",None)
    seconds_budget=args.seconds if args.seconds is not None else (86400 if target_games else 3600)
    budget_end=start+seconds_budget
    reserve=min(15,seconds_budget*.15)
    iteration=accepted=total_train_games=0
    n_candidates=1 if workers==1 else max(2,workers//2)
    with closing(sqlite3.connect(directory/"training.sqlite")) as db:
        db.executescript("""
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=NORMAL;
          CREATE TABLE policies (id INTEGER PRIMARY KEY, policy_json TEXT NOT NULL UNIQUE);
          CREATE TABLE drafts (id INTEGER PRIMARY KEY, bp_json TEXT NOT NULL UNIQUE);
          CREATE TABLE evaluations (
            id INTEGER PRIMARY KEY, stage TEXT NOT NULL, attempt INTEGER NOT NULL,
            candidate TEXT NOT NULL, seed INTEGER NOT NULL, map TEXT NOT NULL,
            side TEXT NOT NULL, opponent TEXT NOT NULL, won INTEGER NOT NULL,
            control_for INTEGER NOT NULL, control_against INTEGER NOT NULL,
            winner TEXT, first TEXT NOT NULL, reason TEXT NOT NULL, rounds INTEGER NOT NULL,
            kills_for INTEGER NOT NULL, kills_against INTEGER NOT NULL,
            policy_id INTEGER NOT NULL REFERENCES policies(id),
            draft_id INTEGER NOT NULL REFERENCES drafts(id)
          );
          CREATE INDEX evaluations_stage ON evaluations(stage, attempt);
        """)
        identifiers = {"policies": {}, "drafts": {}}

        def reference(table, column, value):
            known=identifiers[table]
            if value not in known:
                cursor=db.execute(f"INSERT INTO {table} ({column}) VALUES (?)",(value,))
                known[value]=cursor.lastrowid
            return known[value]

        def save_outcome(stage, attempt, label, seed, map_id, side, style, profile, outcome):
            rival=e.other(side)
            policy_id=reference("policies","policy_json",encode(profile))
            draft_id=reference("drafts","bp_json",encode(outcome["draft"]))
            db.execute("""INSERT INTO evaluations
                (stage,attempt,candidate,seed,map,side,opponent,won,control_for,control_against,
                 winner,first,reason,rounds,kills_for,kills_against,policy_id,draft_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (stage,attempt,label,seed,map_id,side,style,int(outcome["winner"]==side),
                 outcome["score"][side],outcome["score"][rival],outcome["winner"],outcome["first"],
                 outcome["reason"],outcome["rounds"],outcome["kills"][side],outcome["kills"][rival],
                 policy_id,draft_id))

        pool=ProcessPoolExecutor(max_workers=workers,initializer=_init_worker,initargs=(e.__name__,p.__name__)) if workers>1 else None
        try:
            def run_batch(tasks):
                if pool is None:
                    return [training_game(*t) for t in tasks]
                chunk=max(1,len(tasks)//(workers*2))
                return list(pool.map(_run_eval_task,tasks,chunksize=chunk))

            while time.monotonic()<budget_end-reserve and (target_games is None or total_train_games<target_games):
                iteration+=1
                candidates=[p.mutate(current,rng) for _ in range(n_candidates)]
                slots=list(schedule(args.seed,"training",3,(iteration-1)*3,getattr(args,"mode",None)))
                profiles=[("incumbent",current)]+[(f"trial-{i+1}",c) for i,c in enumerate(candidates)]
                meta=[]
                tasks=[]
                for label,prof in profiles:
                    for seed,map_id,side,style in slots:
                        meta.append((label,prof,seed,map_id,side,style))
                        tasks.append((prof,seed,map_id,side,style))
                outcomes=run_batch(tasks)
                scores={label:0 for label,_ in profiles}
                for (label,prof,seed,map_id,side,style),outcome in zip(meta,outcomes):
                    save_outcome("train",iteration,label,seed,map_id,side,style,prof,outcome)
                    scores[label]+=grade(outcome,side)
                db.commit()
                total_train_games+=len(outcomes)
                best_idx,best_label=max(enumerate(f"trial-{i+1}" for i in range(n_candidates)),key=lambda pair:scores[pair[1]])
                if scores[best_label]>scores["incumbent"]:
                    current=candidates[best_idx]
                    accepted+=1
                    write_json(champion_file,current)
                if iteration%10==0:
                    rate=total_train_games/max(.01,time.monotonic()-start)
                    print(f"已评估 {iteration} 轮（{total_train_games} 局，{rate:.1f} 局/秒），采纳 {accepted} 次",file=sys.stderr,flush=True)

            validation=[]
            comparisons=[]
            holdout_slots=list(schedule(args.seed,"holdout",3,mode=getattr(args,"mode",None)))
            if time.monotonic()<budget_end:
                base_prof=p.baseline()
                h_tasks=[(current,s,m,side,st) for s,m,side,st in holdout_slots]+[(base_prof,s,m,side,st) for s,m,side,st in holdout_slots]
                h_outcomes=run_batch(h_tasks)
                n_h=len(holdout_slots)
                for (seed,map_id,side,style),outcome,control in zip(holdout_slots,h_outcomes[:n_h],h_outcomes[n_h:]):
                    save_outcome("holdout",iteration,"final",seed,map_id,side,style,current,outcome)
                    save_outcome("holdout-baseline",iteration,"balanced",seed,map_id,side,style,base_prof,control)
                    validation.append({"side":side,"winner":outcome["winner"],"map":map_id,"score":outcome["score"]})
                    comparisons.append((outcome["winner"]==side,control["winner"]==side))
                db.commit()
        finally:
            if pool is not None:
                pool.shutdown(wait=True)
        count=db.execute("SELECT count(*) FROM evaluations WHERE stage='train'").fetchone()[0]
    elapsed=round(time.monotonic()-start,2)
    report={
        "protocol":getattr(e,"PROTOCOL",1),"seed":args.seed,"workers":workers,
        "seconds_requested":seconds_budget,"games_requested":target_games,
        "seconds_elapsed":elapsed,"training_games":count,
        "games_per_second":round(count/max(.01,elapsed),2),
        "attempts_started":iteration,"accepted":accepted,
        "holdout_wins":sum(row["winner"]==row["side"] for row in validation),
        "holdout_games":len(validation),"holdout":validation,
        "holdout_win_rate":round(sum(r["winner"]==r["side"] for r in validation)/len(validation),4) if validation else None,
        "holdout_comparison":{
            "matched_games":len(comparisons),"trained_wins":sum(a for a,_ in comparisons),
            "baseline_wins":sum(b for _,b in comparisons),
        },
        "policy":str(champion_file.resolve()),
    }
    if hasattr(e,"BALANCE"):
        report["balance"]=e.BALANCE
    write_json(directory/"report.json",report)
    show(report)



def serve(args):
    with closing(connect(args.db)) as db:
        fetch(db)
    tokens = {side: secrets.token_urlsafe(24) for side in e.SIDES}
    viewer = Path(__file__).with_name(getattr(e,"VIEWER","观赛.html")).read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def answer(self, code, data, content_type="application/json; charset=utf-8"):
            payload = data if isinstance(data, bytes) else encode(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(payload)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(payload)

        def authenticated(self):
            token=self.headers.get("Authorization","")
            return next((side for side in e.SIDES if secrets.compare_digest(
                token.encode("utf-8"), ("Bearer "+tokens[side]).encode("utf-8"))), None)

        def do_GET(self):
            if self.path=="/":
                self.answer(200,viewer,"text/html; charset=utf-8")
                return
            if self.path.startswith("/maps/") and self.path.endswith(".png"):
                name=self.path[6:]
                if name[:-4].isdigit():
                    img_path=Path(__file__).with_name("maps")/name
                    if img_path.is_file():
                        self.answer(200,img_path.read_bytes(),"image/png")
                        return
                self.answer(404,{"error":"地图图片不存在。"})
                return
            if self.path.startswith("/avatars/") and self.path.endswith(".png"):
                name=self.path[9:]
                if name[:-4].isalnum():
                    img_path=Path(__file__).with_name("avatars")/name
                    if img_path.is_file():
                        self.answer(200,img_path.read_bytes(),"image/png")
                        return
                self.answer(404,{"error":"英雄头像不存在。"})
                return
            if self.path=="/rules":
                self.answer(200,rules_data())
                return
            if self.path not in ("/state","/watch"):
                self.answer(404,{"error":"路径不存在。"})
                return
            side=self.authenticated() if self.path=="/state" else None
            if self.path=="/state" and not side:
                self.answer(401,{"error":"需要本队令牌。"})
                return
            try:
                with closing(connect(args.db)) as db:
                    state=fetch(db)
                if self.path=="/watch":
                    state["pending"]={}
                    if state["phase"]!="finished":
                        state.pop("seed",None)
                    self.answer(200,state)
                else:
                    self.answer(200,e.observation(state,side))
            except (ValueError,sqlite3.Error) as exc:
                self.answer(500,{"error":str(exc)})

        def do_POST(self):
            if self.path!="/submit":
                self.answer(404,{"error":"路径不存在。"})
                return
            side=self.authenticated()
            if not side:
                self.answer(401,{"error":"需要本队令牌。"})
                return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 8192:
                    raise ValueError("请求需要 1 到 8192 字节的 JSON。")
                packet=json.loads(self.rfile.read(length))
                result=transact(args.db,side,lambda _:packet)
            except (ValueError,sqlite3.Error) as exc:
                self.answer(400,{"error":str(exc)})
                return
            self.answer(200,result)

        def log_message(self, format, *values):
            return

    with ThreadingHTTPServer((args.host,args.port),Handler) as server:
        url=f"http://{args.host}:{server.server_port}"
        print(encode({"url":url,"tokens":tokens}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def positive(raw):
    value=int(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("需要正整数")
    return value


def arguments():
    parser=argparse.ArgumentParser(description="原创三人竞技场比赛和训练工具")
    sub=parser.add_subparsers(required=True)
    def command(name, fn):
        result=sub.add_parser(name)
        result.set_defaults(run=fn)
        return result

    def match_settings(cmd):
        cmd.add_argument("--map",choices=e.MAPS,default=getattr(e,"DEFAULT_MAP","warehouse"))
        cmd.add_argument("--seed",type=int,default=17)
        cmd.add_argument("--first",choices=e.SIDES)

    def players(cmd):
        cmd.add_argument("--a",help="A / X 策略 JSON，省略则用基线")
        cmd.add_argument("--b",help="B / Y 策略 JSON，省略则用基线")

    def training_mode(cmd):
        if hasattr(e,"DEFAULT_TOURNAMENT_MODE"):
            cmd.add_argument("--mode",choices=["all",*sorted({m["mode"] for m in e.MAPS.values()})],
                             default=e.DEFAULT_TOURNAMENT_MODE)

    command("rules",rules)
    match=command("play",play)
    match_settings(match)
    players(match)
    match.add_argument("--replay")

    league=command("series",series)
    players(league)
    league.add_argument("--pairs",type=positive,default=3)
    league.add_argument("--seed",type=int,required=True)
    league.add_argument("--out",required=True)
    training_mode(league)

    finals=command("bo7",bo7)
    players(finals)
    finals.add_argument("--seed",type=int,required=True)
    finals.add_argument("--out",required=True)
    finals.add_argument("--sets",type=positive,default=7,help="总盘数（默认 BO7，先赢 4 盘夺冠）")
    finals.add_argument("--set-games",type=positive,default=3,help="每盘同图局数（默认 BO3，先赢 2 局拿 1 盘）")
    finals.add_argument("--maps",help="可选：手动指定逗号分隔的地图 ID 列表")
    if hasattr(e,"DEFAULT_TOURNAMENT_MODE"):
        finals.add_argument("--mode",choices=["all",*sorted({m["mode"] for m in e.MAPS.values()})],default="all")

    if hasattr(p,"coach_report"):
        creport=command("coach-report",coach_report_cmd)
        creport.add_argument("--policy",help="策略 policy.json，省略则用基线")
        creport.add_argument("--map",choices=e.MAPS,help="指定单张地图 ID")
        creport.add_argument("--mode",choices=sorted({m["mode"] for m in e.MAPS.values()}),help="指定单个模式")
        creport.add_argument("--top",type=positive,default=10,help="输出推荐前 N 名英雄")
        creport.add_argument("--out",help="可选：将报告保存为 JSON 文件")

    if hasattr(p,"recommend_bp"):
        bp_parser=command("bp",bp_cmd)
        bp_parser.add_argument("--policy",default="builtin",help="策略 policy.json / team.py，默认使用内置战队（builtin）")
        bp_parser.add_argument("--map",choices=e.MAPS,default=getattr(e,"DEFAULT_MAP","hard-rock-mine"))
        bp_parser.add_argument("--bans",default="",help="已禁英雄（逗号分隔，支持中文名或英文 ID）")
        bp_parser.add_argument("--ours",default="",help="己方已选英雄（逗号分隔）")
        bp_parser.add_argument("--enemy",default="",help="敌方已选英雄（逗号分隔）")
        bp_parser.add_argument("--action",choices=("pick","ban"),default="pick")
        bp_parser.add_argument("--top",type=positive,default=5)
        bp_parser.add_argument("--interactive","-i",action="store_true",help="进入实时交互式动态 BP 教练模式")

    server=command("serve",serve)
    server.add_argument("--db",required=True)
    server.add_argument("--host",default="127.0.0.1")
    server.add_argument("--port",type=int,default=8769)

    new=command("live-new",live_new)
    new.add_argument("--db",required=True)
    match_settings(new)
    for name, fn in (("state",read_state),("submit",live_submit),("auto",live_auto)):
        cmd=command(name,fn)
        cmd.add_argument("--db",required=True)
        cmd.add_argument("--side",choices=e.SIDES,required=True)
        if name=="submit":
            cmd.add_argument("--packet",help="JSON 文件。省略时从标准输入读取")
        elif name=="auto":
            cmd.add_argument("--policy")

    board=command("view",view)
    origin=board.add_mutually_exclusive_group(required=True)
    origin.add_argument("--db")
    origin.add_argument("--replay")
    board.add_argument("--round",type=int)

    replay=command("export",export)
    replay.add_argument("--db",required=True)
    replay.add_argument("--out",required=True)
    trainer=command("train",train)
    trainer.add_argument("--seconds",type=positive,default=None,help="训练时长上限（秒），未设 --games 时默认 3600")
    trainer.add_argument("--games",type=positive,default=None,help="目标训练局数（例如 --games 100000）")
    trainer.add_argument("--workers",type=positive,default=os.cpu_count() or 1,help="并行进程数，默认自动拉满全部 CPU 核心")
    trainer.add_argument("--seed",type=int,default=17)
    trainer.add_argument("--out",required=True)
    trainer.add_argument("--initial")
    training_mode(trainer)
    benchmark=command("bench",bench)
    benchmark.add_argument("--seed",type=int,required=True)
    benchmark.add_argument("--pairs",type=positive,default=3)
    benchmark.add_argument("--workers",type=positive,default=os.cpu_count() or 1,help="并行进程数")
    benchmark.add_argument("--policy")
    benchmark.add_argument("--out")
    training_mode(benchmark)
    return parser.parse_args()


def main(engine_backend=e, policy_backend=p):
    global e,p
    e,p=engine_backend,policy_backend
    try:
        args=arguments()
        args.run(args)
    except (OSError,ValueError,sqlite3.Error) as exc:
        print(encode({"error":str(exc)}),file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
