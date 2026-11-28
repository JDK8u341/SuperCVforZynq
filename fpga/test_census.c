/* Independent whole-domain oracle for P1 and P2 in the initial 5x5 box.
 * Build with a C99 GCC/Clang compiler. No FPGA or PYNQ imports required.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

/* For each possible triple of w-bit rows, compute the (w+2)-bit next row.
 * Two padding columns cover births immediately outside the original box.
 * The local 3x3 neighborhood includes the center cell in the total.
 */
static uint16_t *make_row_table(unsigned width) {
    const unsigned entries = 1u << (3 * width);
    const unsigned row_mask = (1u << width) - 1;
    uint16_t *table = malloc(entries * sizeof(*table));
    if (table == NULL) return NULL;
    for (unsigned key = 0; key < entries; ++key) {
        unsigned above = (key & row_mask) << 2;
        unsigned center = ((key >> width) & row_mask) << 2;
        unsigned below = (key >> (2 * width)) << 2;
        unsigned output = 0;
        for (unsigned x = 0; x < width + 2; ++x) {
            unsigned sum = __builtin_popcount((above >> x) & 7)
                         + __builtin_popcount((center >> x) & 7)
                         + __builtin_popcount((below >> x) & 7);
            unsigned alive = (center >> (x + 1)) & 1;
            output |= (sum == 3 || (sum == 4 && alive)) << x;
        }
        table[key] = (uint16_t)output;
    }
    return table;
}

int main(void) {
    uint16_t *first_step = make_row_table(5);
    uint16_t *second_step = make_row_table(7);
    unsigned still = 0, oscillator = 0;
    if (first_step == NULL || second_step == NULL) {
        fputs("Could not allocate row tables.\n", stderr);
        free(first_step);
        free(second_step);
        return EXIT_FAILURE;
    }
    /* Zero seed is omitted because the requested minimum population is one. */
    for (unsigned seed = 1; seed < (1u << 25); ++seed) {
        unsigned original[9] = {0}, generation_one[11] = {0};
        int same_one = 1, same_two = 1;
        for (unsigned y = 0; y < 5; ++y)
            original[y + 2] = (seed >> (5*y)) & 31;
        for (unsigned y = 0; y < 7; ++y) {
            unsigned key = original[y] | (original[y+1] << 5) | (original[y+2] << 10);
            generation_one[y + 2] = first_step[key];
            same_one &= generation_one[y + 2] == (original[y + 1] << 1);
        }
        if (same_one) {
            ++still;
            continue;
        }
        for (unsigned y = 0; y < 9; ++y) {
            unsigned key = generation_one[y] | (generation_one[y+1] << 7)
                         | (generation_one[y+2] << 14);
            if (second_step[key] != (original[y] << 2)) {
                same_two = 0;
                break;
            }
        }
        oscillator += same_two;
    }
    free(first_step);
    free(second_step);
    printf("P1=%u, P2 recurrence=%u, P2 fundamental=%u\n", still, still + oscillator, oscillator);
    return still == 416 && oscillator == 144 ? EXIT_SUCCESS : EXIT_FAILURE;
}
