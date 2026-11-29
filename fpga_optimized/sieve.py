"""Compile conservative four-step B3/S23 bounds for incomplete P4 seeds."""
from itertools import combinations


# Leave a dead halo wider than the four-step speed-of-light cone.
PITCH = 16


def spatial_bit(i):
    y, x = divmod(i, 5)
    return 1 << ((y+5)*PITCH + x+5)


def thresholds(s):
    # Site masks with at least two, three, and four live neighbors.
    a, b = s << 1, s >> 1
    pair, carry = a ^ b, a & b
    parity, high = pair ^ s, carry | (pair & s)
    a, b = parity << PITCH, parity >> PITCH
    odd = a ^ b ^ pair
    c = (a & b) | ((a ^ b) & pair)
    a, b = high << PITCH, high >> PITCH
    two = a | b | c | carry
    four = (a & b) | (c & carry) | ((a | b) & (c | carry))
    return two, four | (two & odd), four


def advance_bounds(low, high):
    l2, l3, l4 = thresholds(low)
    h2, h3, h4 = thresholds(high)
    return l2 & ~h4 & (low | l3), (~l4 & h3) | (high & ~l3 & h2)


def possible(on, unknown):
    low, high = on, on | unknown
    target_low, target_high = low << (PITCH+1), high << (PITCH+1)
    for _ in range(4):
        low, high = advance_bounds(low, high)
    return not ((low & ~target_high) | (target_low & ~high))


def subsets(positions):
    words = [0]
    for p in positions:
        words += [v | (1 << p) for v in words]
    return words


def domains(height, suffix_width, sparse=False):
    # A compact corner leaves exterior cells on the opposite edge determinate.
    cells = sorted(range(5*height), key=lambda i: (i%5+i//5, i%5))
    suffix, prefix = cells[:suffix_width], cells[suffix_width:]
    unknown = sum(spatial_bit(i) for i in suffix)
    prefixes = (combo for k in range(6 if sparse else len(prefix)+1)
                for combo in combinations(prefix, k))
    survivors = [sum(1 << i for i in combo) for combo in prefixes
                 if possible(sum(spatial_bit(i) for i in combo), unknown)]
    return suffix, survivors


def generate(out, lanes):
    lines = ['module p4_stream(input clk,h5,input [2:0] pop,input [23:0] address,',
             f'output [{25*lanes-1}:0] seeds, output reg [23:0] first, size);']

    def rom(name, words, addr):
        filename = f'p4_{name}.mem'
        (out/filename).write_text(''.join(f'{v:07x}\n' for v in words))
        lines.extend([f'(* rom_style="block" *) reg [24:0] mem_{name}[0:{len(words)-1}];',
                      f'initial $readmemh("{filename}",mem_{name});',
                      f'reg [24:0] {name}; always @(posedge clk) {name}<=mem_{name}[{addr}];'])

    bits = lanes.bit_length()-1
    sparse_lanes = [[] for _ in range(lanes)]
    sizes = {}
    for h, n in ((4,5), (5,8)):
        holes, prefixes = domains(h,n)
        rom(f'dense{h}', prefixes, f'address >> {n-bits}')
        sizes[h,0] = 0, len(prefixes) << n
        lines.append(f'wire [{n-1}:0] low{h} [0:{lanes-1}];')
        lines.append(f'reg [{n-1}:0] suffix{h}; always @(posedge clk) suffix{h}<=address << {bits};')
        for lane in range(lanes):
            lines.append(f"assign low{h}[{lane}]=suffix{h}|{n}'d{lane};")
            scatter = ','.join(f'low{h}[{lane}][{holes.index(i)}]' if i in holes else "1'b0"
                               for i in reversed(range(25)))
            lines.append(f'wire [24:0] seed{h}_{lane}=dense{h} | {{{scatter}}};')
        if n != 5:
            holes, prefixes = domains(h,5,sparse=True)
        tails = subsets(holes)
        by_weight = [[] for _ in range(6)]
        for prefix in prefixes:
            k = prefix.bit_count()
            if k <= 5:
                for tail in tails:
                    weight = k + tail.bit_count()
                    if 1 <= weight <= 5:
                        by_weight[weight].append(prefix | tail)
        for k in range(1,6):
            seeds = by_weight[k]
            sizes[h,k] = len(sparse_lanes[0]), len(seeds)
            for i in range(0,len(seeds),lanes):
                for lane in range(lanes):
                    sparse_lanes[lane].append(seeds[i+lane] if i+lane<len(seeds) else 0)

    for lane, words in enumerate(sparse_lanes):
        rom(f'sparse{lane}',words,'address')
        lines.append(f'assign seeds[{25*lane}+:25]=pop!=0 ? sparse{lane} : '
                     f'h5 ? seed5_{lane} : seed4_{lane};')
    lines.append('always @* case ({h5,pop})')
    for (h,k),(first,size) in sizes.items():
        lines.append(f"4'd{8*(h-4)+k}: begin first=24'd{first}; size=24'd{size}; end")
    lines.extend(['default: begin first=0; size=0; end','endcase','endmodule'])
    (out/'stream.v').write_text('\n'.join(lines)+'\n')
