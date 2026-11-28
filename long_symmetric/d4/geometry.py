"""D4 cosets for the off-axis cells of a 5x5 seed; depends only on coordinates."""
from itertools import product

RING = [y*5+x for y,x in product(range(5),repeat=2)
        if sorted((abs(x-2),abs(y-2))) == [1,2]]
FREE = [index for index in range(25) if index not in RING]


def transform(index,g):
    y,x = divmod(index,5)
    if g & 1: x=4-x
    if g & 2: y=4-y
    if g & 4: x,y=y,x
    return 5*y+x


def ring_images(value):
    return [sum(((value>>k)&1) << RING.index(transform(index,g))
                for k,index in enumerate(RING)) for g in range(8)]


def classes():
    rows=[]
    cover=set()
    for value in range(256):
        images=ring_images(value)
        if min(images)!=value: continue
        first={image:images.index(image) for image in images}
        assert not cover.intersection(first)
        cover.update(first)
        rows.append((value,sum(1<<g for g in first.values())))
    assert len(rows)==43 and cover==set(range(256))
    return rows
