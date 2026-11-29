"""Factor sparse transfer sums without evaluating the frontier or any path count."""
from collections import Counter

BANK_SIZE=32768


def words(rows):
    """Actual padded PL stream length of one linear layer."""
    n=sum((sum((w+2046)//2047 for _,w in r)+1)//2 for r in rows)
    return max(16,(n+15)&~15)


def split(rows):
    """Dictionary of frequent adjacent subexpressions, with exact word accounting."""
    original=words(rows)
    if original<128:
        return None
    symbols={}
    definitions=[]
    def intern(expr):
        index=symbols.get(expr)
        if index is None:
            index=len(definitions)
            symbols[expr]=index
            definitions.append(expr)
        return index
    current=[[intern((entry,)) for entry in row] for row in rows]
    best=original
    selected=None
    for _ in range(4):
        frequency=Counter(pair for row in current for pair in zip(row,row[1:]))
        live={i for row in current for i in row}
        # Keep space for old symbols: an unpaired occurrence still needs its
        # original expression. Actual usage is compacted after each round.
        room=BANK_SIZE-len(live)
        if room<=0: break
        scores=dict((pair,n) for pair,n in frequency.most_common(room) if n>=3)
        if not scores:break
        merged={}
        following=[]
        for row in current:
            new=[]
            i=0
            while i<len(row):
                pair=tuple(row[i:i+2])
                score=scores.get(pair,0)
                if score and (i+2>=len(row) or score>=scores.get((row[i+1],row[i+2]),0)):
                    token=merged.get(pair)
                    if token is None:
                        token=intern(definitions[pair[0]]+definitions[pair[1]])
                        merged[pair]=token
                    new.append(token)
                    i+=2
                else:
                    new.append(row[i])
                    i+=1
            following.append(new)
        if not merged:break
        current=following
        ids=sorted({i for row in current for i in row})
        before=[definitions[i] for i in ids]
        cost=words(before)+max(16,(sum((len(row)+1)//2 for row in current)+15)&~15)
        if cost<best and len(ids)<=BANK_SIZE:
            remap={old:new for new,old in enumerate(ids)}
            after=[tuple((remap[token],1) for token in row) for row in current]
            selected=before,after
            best=cost
    return selected


def optimize(layers,pairs,height):
    """Keep the last two numerical frontiers aligned for an odd-height join."""
    if not height%2 and len(pairs)>=128:
        layers,pairs=fold_reflections(layers,pairs)
    result=[]
    for k,rows in enumerate(layers):
        # Odd heights join with the preceding original frontier. Splitting
        # the last layer would overwrite it in the two-bank machine.
        replacement=None if height%2 and k==len(layers)-1 else split(rows)
        if replacement and 2*(len(result)+2+len(layers)-1-k)-2-(height%2)<=124:
            result.extend(replacement)
        else:
            result.append(rows)
    return result,pairs


def fold_reflections(layers,pairs):
    """Absorb repeated symmetric product multiplicities into endpoint weights."""
    multiplicities=Counter((min(a,b),max(a,b)) for a,b in pairs)
    neighbors=[[] for _ in layers[-1]]
    for (a,b),n in multiplicities.items():
        neighbors[a].append((b,n))
        if a!=b:neighbors[b].append((a,n))
    # Use a conservative bound, independent of the actual path counts. Scaling
    # a 32-bit half-count must never wrap before its 64-bit product is taken.
    bound=1
    for layer in layers:
        bound*=max((sum(w for _,w in row) for row in layer),default=0)
    scales=[1]*len(neighbors)
    for _ in range(2):
        for a,adj in enumerate(neighbors):
            new=2*scales[a]
            if (adj and new*bound<1<<32 and
                    all(n%(new*(new if a==b else scales[b]))==0 for b,n in adj)):
                scales[a]=new
    final=[tuple((c,w*scale) for c,w in row) if scale!=1 else row
           for scale,row in zip(scales,layers[-1])]
    reduced=[(a,b) for (a,b),n in multiplicities.items()
             for _ in range(n//(scales[a]*scales[b]))]
    old=words(layers[-1])+((len(pairs)+15)&~15)
    new=words(final)+((len(reduced)+15)&~15)
    if new>=old:return layers,pairs
    return layers[:-1]+[final],reduced


def control(height,layers):
    # The sequencer derives depth from (control+3)//2, and uses bit 0 to
    # select which bank supplies the second join operand.
    return 2*len(layers)-2-(height%2)


def bisect_masks(width,height,masks):
    """Partition the remaining phase-zero seeds disjointly near the join."""
    rows=list(masks or [(0,0)]*height)
    for y in sorted(range(height),key=lambda k:abs(2*k-height+1)):
        on,off=rows[y]
        for x in sorted(range(width),key=lambda k:abs(2*k-width+1)):
            bit=1<<x
            if (on|off)&bit:continue
            live=list(rows)
            dead=list(rows)
            live[y]=(on|bit,off)
            dead[y]=(on,off|bit)
            return tuple(live),tuple(dead)
    raise ValueError("fully specified phase-zero template still exceeds the frontier capacity")
