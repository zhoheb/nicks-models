import sqlite3,json
from pathlib import Path
from datetime import datetime,timezone
from model_config import DB_PATH
ROOT=Path(__file__).resolve().parent.parent
DB=ROOT/DB_PATH
DB.parent.mkdir(parents=True,exist_ok=True)
def conn():
 c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;return c
def init():
 with conn() as c:
  c.executescript("""
  CREATE TABLE IF NOT EXISTS model_runs(id INTEGER PRIMARY KEY,created_at TEXT,model_version TEXT,train_seasons TEXT,validation_season INT,test_season INT,metrics_json TEXT);
  CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY,created_at TEXT,game_id TEXT,market TEXT,selection TEXT,projection REAL,probability REAL,fair_line REAL,market_line REAL,market_price REAL,edge REAL,evidence REAL,status TEXT,model_version TEXT,reasons_json TEXT,against_json TEXT);
  CREATE TABLE IF NOT EXISTS market_snapshots(id INTEGER PRIMARY KEY,observed_at TEXT,event_id TEXT,game TEXT,market TEXT,selection TEXT,line REAL,price REAL,book TEXT);
  CREATE TABLE IF NOT EXISTS ml_receipts(
    id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,game_key TEXT NOT NULL UNIQUE,game_date TEXT,game_time TEXT,
    away TEXT,home TEXT,selection TEXT,model_probability REAL,fair_ml REAL,market_ml REAL,
    no_vig_market_probability REAL,probability_edge REAL,strength_score REAL,strength_label TEXT,
    book TEXT,closing_ml REAL,result TEXT,stake_units REAL DEFAULT 1.0,profit_units REAL,clv_probability REAL,
    status TEXT DEFAULT 'OPEN',model_version TEXT DEFAULT '4.8');
  """)
def save_run(version,train,val,test,metrics):
 init();
 with conn() as c:c.execute("INSERT INTO model_runs(created_at,model_version,train_seasons,validation_season,test_season,metrics_json) VALUES(?,?,?,?,?,?)",(datetime.now(timezone.utc).isoformat(),version,json.dumps(train),val,test,json.dumps(metrics)))
def latest_run():
 init();
 with conn() as c:
  r=c.execute("SELECT * FROM model_runs ORDER BY id DESC LIMIT 1").fetchone()
  return dict(r) if r else None

def save_ml_receipt(r):
 init()
 with conn() as c:
  c.execute("""INSERT OR IGNORE INTO ml_receipts(
   created_at,game_key,game_date,game_time,away,home,selection,model_probability,fair_ml,market_ml,
   no_vig_market_probability,probability_edge,strength_score,strength_label,book,stake_units,status,model_version)
   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
   (r["created_at"],r["game_key"],r.get("game_date"),r.get("game_time"),r.get("away"),r.get("home"),
    r.get("selection"),r.get("model_probability"),r.get("fair_ml"),r.get("market_ml"),
    r.get("no_vig_market_probability"),r.get("probability_edge"),r.get("strength_score"),
    r.get("strength_label"),r.get("book"),r.get("stake_units",1.0),"OPEN","4.8"))
def receipts():
 init()
 with conn() as c:return [dict(x) for x in c.execute("SELECT * FROM ml_receipts ORDER BY game_date DESC,game_time DESC,id DESC").fetchall()]
def update_receipt(receipt_id,closing_ml=None,result=None):
 init()
 with conn() as c:
  r=c.execute("SELECT * FROM ml_receipts WHERE id=?",(receipt_id,)).fetchone()
  if not r:return False
  d=dict(r); profit=d.get("profit_units"); status=d.get("status")
  if result in ("W","L","PUSH"):
   stake=float(d.get("stake_units") or 1)
   if result=="W":
    o=float(d["market_ml"]); profit=stake*(o/100 if o>0 else 100/abs(o))
   elif result=="L":profit=-stake
   else:profit=0.0
   status="GRADED"
  clv=None
  if closing_ml is not None and d.get("market_ml") is not None:
   def imp(o):
    o=float(o);return 100/(o+100) if o>0 else abs(o)/(abs(o)+100)
   clv=imp(closing_ml)-imp(d["market_ml"])
  c.execute("UPDATE ml_receipts SET closing_ml=COALESCE(?,closing_ml),result=COALESCE(?,result),profit_units=?,clv_probability=COALESCE(?,clv_probability),status=? WHERE id=?",
            (closing_ml,result,profit,clv,status,receipt_id))
  return True
