"""Prove the range of possible live cells for every possible 5x5 initial seed."""
from collections import Counter

possible = {(x, y) for x in range(5) for y in range(5)}
for t in range(4):
    neighbors = Counter((x+i,y+j) for x,y in possible
                        for i in (-1,0,1) for j in (-1,0,1) if i or j)
    # Overapproximate B3/S23. Treat every possibly live neighbor as selectable.
    possible = {p for p,n in neighbors.items() if n >= 3 or n >= 2 and p in possible}
assert all(-3<=x<=7 and -3<=y<=7 for x,y in possible)
print("All generation-four live cells lie within [-3,7]^2.")
