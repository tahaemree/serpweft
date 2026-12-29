"""Prepare a blind sample, then score independently annotated detector decisions."""
import json
from pathlib import Path
import sys


def review(rows, labels=None):
    items = sorted(rows,key=lambda row:row["sha256"])[:500]
    if labels is None:
        return [dict(sha256=x["sha256"], check="missing_alt", present=None) for x in items]
    expected = {x["sha256"]:x["missing_alt"] for x in items}
    if (len(labels)!=len(items) or {x["sha256"] for x in labels}!=set(expected)
            or any(x["check"]!="missing_alt" or type(x["present"]) is not bool for x in labels)):
        raise ValueError("Require one complete boolean annotation per sampled document")
    tp = fp = fn = tn = 0
    for x in labels:
        actual = expected[x["sha256"]]
        truth = x["present"]
        tp += actual and truth
        fp += actual and not truth
        fn += not actual and truth
        tn += not actual and not truth
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None)


if __name__=="__main__":
    rows=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))["rows"]
    labels=json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig")) if len(sys.argv)>2 else None
    print(json.dumps(review(rows,labels),indent=2))
