// Draws every compiled animation on screens of several sizes and checks that nothing leaves the glass.
// With an argument, writes a contact sheet of them to that folder.
#include "raster_gfx.h"
#include "vector.h"

int main(int argc, char **argv) {
  const ArtScreen screens[] = {{466, 466, true, 0}, {410, 502, false, 88}, {240, 240, true, 0}, {320, 240, false, 0},
                               {800, 480, false, 0}, {172, 320, false, 30}};
  int bad = 0, n = 0;
  for (const ArtScreen &s : screens) {
    for (int a = 0; a < ART_COUNT; a++) {
      for (uint32_t ms = 0; ms < ART[a].loop_ms; ms += 90) {
        Raster r(s.w, s.h);
        artDraw(r, s, a, ms, (ms % 900) / 900.0f, ms % 1800 ? 1.0f : 0.1f);
        long lit = 0;
        for (uint16_t p : r.px) lit += p != 0;
        if (r.outside || lit < s.w * s.h / 400) { printf("%s %dx%d at %u: outside %ld, lit %ld\n", ART[a].name, s.w, s.h, ms, r.outside, lit); bad++; }
      }
      n++;
      if (argc > 1) {
        Raster r(s.w, s.h);
        const uint32_t show[] = {2900, 1200, 480, 750, 1600, 150, 0};
        artDraw(r, s, a, show[a], a == 3 ? 0.7f : 0);
        char name[512];
        snprintf(name, sizeof(name), "%s/%dx%d_%s.ppm", argv[1], s.w, s.h, ART[a].name);
        FILE *f = fopen(name, "wb");
        fprintf(f, "P6\n%d %d\n255\n", s.w, s.h);
        for (uint16_t p : r.px) {
          uint8_t rgb[3] = {(uint8_t)((p >> 11) << 3), (uint8_t)(((p >> 5) & 63) << 2), (uint8_t)((p & 31) << 3)};
          fwrite(rgb, 1, 3, f);
        }
        fclose(f);
      }
    }
  }
  if (ART_COUNT != 7 || bad) { printf("FAILED (%d)\n", bad); return 1; }
  printf("OK %d\n", n);
  return 0;
}
