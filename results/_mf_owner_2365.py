import json,io,sys
sys.path.insert(0,'scripts')
import update_minute_feed as m
print("minute_feed owner:", m.resolved_lane_owner())
st=json.load(io.open("results/minute_feed_status.json",encoding="utf-8"))
cov=st.get("coverage") or {}
print("block last_completed_session:", cov.get("last_completed_session"))
print("missing:", list((cov.get("missing_sessions") or {}).items())[:3])
print("tails:", cov.get("tail_day_by_symbol"))
