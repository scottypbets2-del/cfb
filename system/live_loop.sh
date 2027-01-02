#!/usr/bin/env bash
# One long-running job instead of a 5-minute schedule (GitHub only ran the 5-minute schedule about once an hour).
# Every 2 minutes: save 1st-half lines near kickoff, check halftimes / grade plays, refresh the schedule feed.
# Pushes right away when a play is posted or graded; otherwise at most every 10 minutes (GitHub Pages build limit).
set -u
END=$((SECONDS + ${LOOP_SECONDS_MIN:-340} * 60))
i=0
git config user.name "cfb-updater"; git config user.email "actions@users.noreply.github.com"
while [ $SECONDS -lt $END ]; do
  # signature = the plays plus how many 1st-half line snapshots are saved (so a new line or play is pushed at once)
  LOOPFILES="probe/live_h1 data/lines/h1_live_cfb.json data/lines/h1_live_cbb.json docs/data/cbb/plays.json docs/data/cbb/schedule.json docs/data/cbb/fgplays.json docs/data/cbb/h1plays.json docs/data/nhl/schedule.json docs/data/nhl/plays.json data/lines/nhl_market.json data/lines/nhl_open.json data/ratings/nhl/model_lines_*.json docs/data/nba/schedule.json docs/data/nba/ratings.json data/ratings/nba/model_lines_*.json docs/data/nba/plays.json docs/data/nba/fgplays.json docs/data/nba/h1plays.json data/lines/h1_live_nba.json data/lines/nba_market.json data/lines/cbb_market.json data/ratings/cbb/model_lines_*.json docs/data/plays.json docs/data/fgplays.json docs/data/h1plays.json docs/data/projections.json data/ratings/model_*.json docs/data/schedule.json docs/data/schedule_season.json data/ratings/model_lines_*.json"
# Save the loop's own files, drop any other local edits, then take the other jobs' updates. Never leaves a half-merged tree.
sync() {
  git rebase --abort 2>/dev/null; git merge --abort 2>/dev/null
  if git ls-files -u | grep -q .; then git reset -q --hard HEAD; fi      # recover from an earlier failed merge
  for f in $LOOPFILES; do [ -e "$f" ] && git add "$f" 2>/dev/null; done
  # never save a damaged file: anything staged that is not valid JSON goes back to the last good version
  git diff --cached --name-only -- '*.json' | python -c "
import json,sys,subprocess
for f in sys.stdin.read().split('\n'):
    if not f: continue
    try: json.load(open(f))
    except FileNotFoundError: pass
    except Exception:
        print('SYNC: bad JSON not saved:', f); subprocess.run(['git','reset','-q','HEAD','--',f]); subprocess.run(['git','checkout','-q','--',f],stderr=subprocess.DEVNULL)
"
  git diff --cached --quiet || git commit -qm "Live update"
  git checkout -q -- . 2>/dev/null
  local out
  out=$(git pull --rebase -X theirs -q 2>&1) && return 0
  git rebase --abort 2>/dev/null
  git clean -qfd                                       # a file another job also added (untracked here) blocks the rebase
  out=$(git pull --rebase -X theirs -q 2>&1) && { echo "SYNC: cleared untracked files"; return 0; }
  git rebase --abort 2>/dev/null
  echo "SYNC: rebase failed, rebuilding on origin: $(echo "$out" | head -3 | tr '\n' ' ')"
  # last resort, cannot stay stuck: take origin as it is and lay the loop's own files on top
  local tmp; tmp=$(mktemp -d)
  for f in $LOOPFILES; do [ -e "$f" ] && cp -r --parents "$f" "$tmp"/; done
  git fetch -q origin main && git reset -q --hard origin/main && git clean -qfd || { echo "SYNC FAILED"; rm -rf "$tmp"; return 1; }
  cp -r "$tmp"/. . ; rm -rf "$tmp"
  for f in $LOOPFILES; do [ -e "$f" ] && git add "$f" 2>/dev/null; done
  git diff --cached --quiet || git commit -qm "Live update"
  return 0
}
sig() { python -c "
import json,glob
p=json.load(open('docs/data/plays.json'))['plays']
import os
p=[p, json.load(open('data/lines/h1_live_cfb.json')) if os.path.exists('data/lines/h1_live_cfb.json') else {}, json.load(open('docs/data/fgplays.json'))['plays'] if os.path.exists('docs/data/fgplays.json') else [], json.load(open('docs/data/h1plays.json'))['plays'] if os.path.exists('docs/data/h1plays.json') else [], json.load(open('docs/data/cbb/plays.json'))['plays'] if os.path.exists('docs/data/cbb/plays.json') else []] + [json.load(open(f))['plays'] for f in ('docs/data/nhl/plays.json','docs/data/cbb/fgplays.json','docs/data/cbb/h1plays.json','docs/data/nba/plays.json','docs/data/nba/fgplays.json','docs/data/nba/h1plays.json') if os.path.exists(f)]
n=sum(len(g.get('snaps') or []) for f in glob.glob('probe/live_h1/*.json') for g in json.load(open(f)).values() if isinstance(g,dict))
print(json.dumps(p,sort_keys=True),n)" 2>/dev/null | md5sum | cut -c1-32; }
  sync                                                # fresh lines, scores and team pages from the other jobs
  before=$(sig)
  python tools/live_h1.py || true
  python system/h2plays.py || true
  SPORT=cbb python system/h2plays.py || true          # college basketball 2nd Half System (same rules)
  SPORT=nba python system/h2plays.py || true          # NBA 2nd Half System (same rules)
  if [ $((i % 15)) -eq 0 ]; then ONLY_IF_SOON=1 python system/projections.py | tail -1 || true; fi   # market lines ~every 30 min before kickoffs
  python system/schedule.py >/dev/null 2>&1 || true
  if [ $((i % 15)) -eq 0 ]; then MARKET=1 python system/cbb_schedule.py || true; else python system/cbb_schedule.py >/dev/null 2>&1 || true; fi   # basketball homepage feed
  if [ $((i % 7)) -eq 0 ]; then python system/nba_model.py >/dev/null 2>&1 || true; fi   # NBA injury report + lineups about every 15 minutes
  if [ $((i % 15)) -eq 0 ]; then python system/nhl_model.py >/dev/null 2>&1 || true; fi   # NHL model + probable goalies about every 30 minutes
  if [ $((i % 7)) -eq 0 ]; then MARKET=1 python system/nhl_schedule.py || true; else python system/nhl_schedule.py >/dev/null 2>&1 || true; fi   # NHL homepage feed (market about every 15 minutes)
  python system/nhlplays.py || true                   # NHL System: Rest Edge + Backup Goalies Over, 60 minutes before puck drop, checked at 15
  if [ $((i % 7)) -eq 0 ]; then MARKET=1 python system/nba_schedule.py || true; else python system/nba_schedule.py >/dev/null 2>&1 || true; fi   # NBA homepage feed
  SPORT=cbb python system/fgplays.py || true          # college basketball Full Game plays (same rules)
  SPORT=nba python system/fgplays.py || true          # NBA Full Game System: 60 minutes before tip, re-checked at 15
  python system/fgplays.py || true                    # Full Game System: alerts 5 hours before kickoff, grading after
  python system/h1plays.py || true                    # 1st Half System: alerts 5 hours before kickoff, grading at halftime
  SPORT=cbb python system/h1plays.py || true          # college basketball 1st Half System (same rules)
  SPORT=nba python system/h1plays.py || true          # NBA 1st Half System (3+ over/under .500, 60 minutes before tip)
  after=$(sig)
  i=$((i + 1))
  if [ "$before" != "$after" ] || [ $((i % 5)) -eq 0 ]; then
    sync && git push -q 2>/dev/null || { sleep 5; sync; git push -q || echo "PUSH FAILED"; }
  fi
  sleep 120
done
