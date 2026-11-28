"""Streaming DIMACS and folded Boolean gates for finite-horizon B3/S23."""
import time


TRUE, FALSE = 1, -1


class Formula:
    def __init__(self, path, n_inputs, deadline):
        self.path, self.deadline = path, deadline
        self.file = path.open("w+b")
        self.file.write(b" " * 80 + b"\n")
        self.variables = 1 + n_inputs
        self.n_inputs = n_inputs
        self.clauses = 0
        self.impossible = False
        self.cache = {}
        # For small repairs, equivalent signals can be recognized exactly. Two
        # missing cells induce only 16 distinct truth tables at every future time.
        self.tables = None
        if n_inputs <= 6:
            n = 1 << n_inputs
            self.full = (1 << n)-1
            self.admissible = self.full
            self.last_signal = self.variables
            self.tables = {1: self.full}
            self.known_tables = {self.full: TRUE, 0: FALSE}
            for i in range(n_inputs):
                pattern = sum(1 << v for v in range(n) if (v >> i) & 1)
                self.tables[i+2] = pattern
                self.known_tables[pattern] = i+2
                self.known_tables[self.full ^ pattern] = -(i+2)
        self.clause((TRUE,))

    def check_time(self):
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise TimeoutError

    def clause(self, literals):
        self.file.write((" ".join(map(str, literals)) + " 0\n").encode("ascii"))
        self.clauses += 1
        if self.clauses & 1023 == 0:
            self.check_time()

    def require(self, lit):
        if lit == FALSE:
            self.impossible = True
        elif lit != TRUE:
            if self.tables is None:
                self.clause((lit,))
            else:
                self.admissible &= self.table(lit)
                if not self.admissible: self.impossible = True

    def table(self, lit):
        v = self.tables[abs(lit)]
        return v if lit > 0 else self.full ^ v

    def literal(self, table):
        if not table & self.admissible: return FALSE
        if not (self.full ^ table) & self.admissible: return TRUE
        if table in self.known_tables: return self.known_tables[table]
        self.last_signal += 1
        v = self.last_signal
        self.tables[v] = table
        self.known_tables[table] = v
        self.known_tables[self.full ^ table] = -v
        return v

    def project_small_query(self):
        if self.tables is None or self.impossible: return
        # The time-expanded constraints are one bit per possible seed. Emit
        # their exact projection onto initial variables, with no auxiliary gates.
        for assignment in range(1 << self.n_inputs):
            if not self.admissible & (1 << assignment):
                self.clause(tuple(-(i+2) if assignment & (1 << i) else i+2
                                  for i in range(self.n_inputs)))

    def allocate(self, key):
        """Return an output literal and whether defining clauses are needed."""
        if key in self.cache:
            return self.cache[key], False
        if self.tables is not None:
            op, *inputs = key
            t = list(map(self.table, inputs))
            if op == "&": value = t[0] & t[1]
            elif op == "^": value = t[0] ^ t[1]
            else: value = (t[0] & t[1]) | (t[1] & t[2]) | (t[0] & t[2])
            return self.literal(value), False
        self.variables += 1
        v = self.variables
        if len(self.cache) >= 32768:
            self.cache.clear()
        self.cache[key] = v
        return v, True

    def both(self, a, b):
        if a == FALSE or b == FALSE or a == -b: return FALSE
        if a == TRUE or a == b: return b
        if b == TRUE: return a
        if b < a: a,b = b,a
        v,new = self.allocate(("&",a,b))
        if new:
            self.clause((-a,-b,v)); self.clause((a,-v)); self.clause((b,-v))
        return v

    def either(self, a, b):
        return -self.both(-a,-b)

    def xor(self, a, b):
        if a == b: return FALSE
        if a == -b: return TRUE
        if abs(a) == 1: return -b if a == TRUE else b
        if abs(b) == 1: return -a if b == TRUE else a
        negate = (a<0) != (b<0)
        a,b = sorted((abs(a),abs(b)))
        v,new = self.allocate(("^",a,b))
        if new:
            self.clause((-a,-b,-v)); self.clause((a,b,-v))
            self.clause((-a,b,v)); self.clause((a,-b,v))
        return -v if negate else v

    def majority(self, a, b, c):
        if a == b or a == c or b == -c: return a
        if b == c or a == -c: return b
        if a == -b: return c
        a,b,c = sorted((a,b,c), key=abs)
        if a == FALSE: return self.both(b,c)
        if a == TRUE: return self.either(b,c)
        v,new = self.allocate(("M",a,b,c))
        if new:
            for x,y in ((a,b),(a,c),(b,c)):
                self.clause((-x,-y,v)); self.clause((x,y,-v))
        return v

    def count(self, inputs):
        """Little-endian binary population, using carry-save triples per column."""
        bits, column = [], list(inputs)
        while column:
            carry = []
            while len(column) >= 3:
                a,b,c = column.pop(),column.pop(),column.pop()
                column.append(self.xor(self.xor(a,b),c))
                carry.append(self.majority(a,b,c))
            if len(column) == 2:
                a,b = column
                bits.append(self.xor(a,b)); carry.append(self.both(a,b))
            else:
                bits.append(column[0])
            column = carry
        return bits

    def at_least(self, bits, k):
        if k <= 0: return TRUE
        if k >= (1 << len(bits)): return FALSE
        ge = TRUE
        for i,v in enumerate(bits):
            ge = self.both(v,ge) if k & (1 << i) else self.either(v,ge)
        return ge

    def cell(self, center, neighbors):
        if self.tables is not None:
            ones = twos = four_or_more = 0
            for v in neighbors:
                bits = self.table(v)
                carry = ones & bits
                four_or_more |= twos & carry
                twos ^= carry
                ones ^= bits
            return self.literal(~four_or_more & twos & (ones | self.table(center)))
        known = neighbors.count(TRUE)
        unknown = [v for v in neighbors if abs(v) != 1]
        if known > 3 or known+len(unknown) < 2: return FALSE
        def rule(n):
            return TRUE if n == 3 else center if n == 2 else FALSE
        if not unknown: return rule(known)
        if len(unknown) == 1:
            u = unknown[0]
            return self.either(self.both(-u,rule(known)), self.both(u,rule(known+1)))
        bits = self.count(unknown)
        ge2,ge3,ge4 = (self.at_least(bits,k-known) for k in (2,3,4))
        return self.both(self.both(ge2,-ge4),self.either(center,ge3))

    def finish_dimacs(self):
        data = "p cnf {} {}".format(self.variables,self.clauses).encode("ascii")
        self.file.seek(0)
        self.file.write(data.ljust(80) + b"\n")
        self.file.seek(0,2)
        self.file.flush()
