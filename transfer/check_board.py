"""Exercise both installed overlays through the public exact-query API."""
import argparse
import json
from pathlib import Path

from exact.query import search_exact
from transfer.benchmark import INT


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    records=[]
    for spec,engine,expected in (
        (dict(rule=INT,width=3,height=3,period=2,statorless=True,count_only=True),None,8),
        (dict(rule=INT,width=3,height=3,period=2,statorless=True,count_only=True),"pl-transfer",8),
        (dict(rule="B/S012345678",width=2,height=32,period=1,count_only=True),"pl-transfer",(1<<64)-1),
        (dict(rule=INT,width=4,height=4,period=1,count_only=True),None,333),
        (dict(rule=INT,width=4,height=4,period=1,limit=2),"pl-transfer",2),
    ):
        result=list(search_exact(spec,engine=engine))
        summary=result[-1]
        assert summary["solutions"]==expected and summary["exhaustive"]==("limit" not in spec)
        if "limit" in spec:
            assert summary["total_solutions"]==333 and len(result)==3
            assert result[0]["rows"]!=result[1]["rows"]
        if engine is None:
            assert summary["engine"]=="pl-rule-signatures"
        records.append(dict(query=spec,rows=result))
    args.output.write_text(json.dumps(records,indent=2)+"\n")
    print("Five public queries passed, including overlay switches, limited witnesses and 64-bit wrap.")


if __name__=="__main__":
    main()
