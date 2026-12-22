"""Approximate line coverage using executable lines reported by CPython."""
import dis
from pathlib import Path
import sys
import types
import unittest

root=Path(__file__).parent.resolve()
files={str(p.resolve()):set() for p in (root/'app').glob('*.py')}


def lines(code):
    result={n for _,n in dis.findlinestarts(code) if n}
    for obj in code.co_consts:
        if isinstance(obj,types.CodeType):
            result.update(lines(obj))
    return result


def trace(frame,event,arg):
    path=frame.f_code.co_filename
    if path not in files:
        return None
    if event=='line':
        files[path].add(frame.f_lineno)
    return trace


if __name__=='__main__':
    sys.settrace(trace)
    suite=unittest.defaultTestLoader.discover(str(root/'tests'))
    result=unittest.TextTestRunner().run(suite)
    sys.settrace(None)
    total=hits=0
    for path,seen in files.items():
        valid=lines(compile(Path(path).read_bytes(),path,'exec'))
        hit=len(valid&seen)
        print(Path(path).name,hit,len(valid),sorted(valid-seen)[:12])
        total+=len(valid)
        hits+=hit
    print('all',hits,total)
    sys.exit(not result.wasSuccessful())
