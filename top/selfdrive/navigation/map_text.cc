// TOP: the road names and the haze on the navigation display map (lettering.py, display_map.py), so that the UI only copies the picture:
// it took a frame of the UI's 6 ms more for each picture, and 20 to 28 for a new name (a comma 3). Called with ctypes.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <new>
#include <vector>

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wshadow"
#define STBTT_STATIC
#define STBTT_malloc(size, user) ((void)(user), ::operator new(size))  // out of memory: as map_fill
#define STBTT_free(pointer, user) ((void)(user), ::operator delete(pointer))
#define STB_TRUETYPE_IMPLEMENTATION
#include "../../../third_party/stb/stb_truetype.h"
#pragma GCC diagnostic pop

namespace {

bool open_font(stbtt_fontinfo &font, const uint8_t *file) {
  const int offset = stbtt_GetFontOffsetForIndex(file, 0);
  return offset >= 0 && stbtt_InitFont(&font, file, offset);
}

// (value * share + other * (255 - share)) / 255, of the four channels
uint32_t mix(uint32_t value, uint32_t other, uint32_t share) {
  uint32_t out = 0;
  for (int shift = 0; shift < 32; shift += 8) {
    out |= (((value >> shift & 255) * share + (other >> shift & 255) * (255 - share) + 127) / 255) << shift;
  }
  return out;
}

}  // namespace

extern "C" {

// how wide a text is (pixels) at a size: the font's height. Less than 0 if the file isn't a font
double map_text_width(const uint8_t *file, double size, const int32_t *text, int32_t count) {
  stbtt_fontinfo font;
  if (!open_font(font, file)) return -1;
  const float scale = stbtt_ScaleForPixelHeight(&font, (float)size);
  double width = 0;
  for (int32_t i = 0; i < count; i++) {
    int advance, bearing;
    stbtt_GetCodepointHMetrics(&font, text[i], &advance, &bearing);
    width += advance * scale;
  }
  return width;
}

// the text's ink (0 to 255) from (x, y), its top left corner, in a picture of nothing. 1, or 0 if the file isn't a font, -1 out of memory
int32_t map_text(const uint8_t *file, double size, const int32_t *text, int32_t count, double x, int32_t y, uint8_t *ink, int32_t width,
                 int32_t height) try {
  stbtt_fontinfo font;
  if (!open_font(font, file)) return 0;
  const float scale = stbtt_ScaleForPixelHeight(&font, (float)size);
  int ascent, descent, gap;
  stbtt_GetFontVMetrics(&font, &ascent, &descent, &gap);
  const int baseline = y + (int)std::lround(ascent * scale);
  std::vector<uint8_t> letter;
  for (int32_t i = 0; i < count; i++) {
    const int glyph = stbtt_FindGlyphIndex(&font, text[i]);
    const int left = (int)std::floor(x);
    const float shift = (float)(x - left);
    int x0, y0, x1, y1;
    stbtt_GetGlyphBitmapBoxSubpixel(&font, glyph, scale, scale, shift, 0, &x0, &y0, &x1, &y1);
    const int columns = x1 - x0, rows = y1 - y0;
    if (glyph != 0 && columns > 0 && rows > 0) {  // a letter the font lacks is left out
      letter.assign((size_t)columns * rows, 0);
      stbtt_MakeGlyphBitmapSubpixel(&font, letter.data(), columns, rows, columns, scale, scale, shift, 0, glyph);
      for (int row = std::max(0, -(baseline + y0)); row < std::min(rows, height - baseline - y0); row++) {
        for (int column = std::max(0, -(left + x0)); column < std::min(columns, width - left - x0); column++) {
          uint8_t &pixel = ink[(int64_t)(baseline + y0 + row) * width + left + x0 + column];
          pixel = (uint8_t)std::min(255, pixel + letter[(size_t)row * columns + column]);
        }
      }
    }
    int advance, bearing;
    stbtt_GetGlyphHMetrics(&font, glyph, &advance, &bearing);
    x += advance * scale;
  }
  return 1;
} catch (const std::bad_alloc &) {
  return -1;
}

// a picture (RGBA, its colors times its alpha) laid over another at (x, y), what's beside that cut off
void map_lay(uint32_t *image, int32_t width, int32_t height, const uint32_t *picture, int32_t columns, int32_t rows, int32_t x, int32_t y) {
  for (int32_t row = std::max(0, -y); row < std::min(rows, height - y); row++) {
    const uint32_t *from = picture + (int64_t)row * columns;
    uint32_t *to = image + (int64_t)(y + row) * width + x;
    for (int32_t column = std::max(0, -x); column < std::min(columns, width - x); column++) {
      const uint32_t alpha = from[column] >> 24;
      if (alpha == 255) {
        to[column] = from[column];
      } else if (alpha > 0) {
        to[column] = from[column] + mix(0, to[column], alpha);
      }
    }
  }
}

// a color over the rows above `thick`, less and less of it down to `clear`
void map_haze(uint32_t *image, int32_t width, int32_t height, uint32_t color, int32_t thick, int32_t clear) {
  std::fill(image, image + (int64_t)std::clamp(thick, 0, height) * width, color);
  for (int32_t row = std::max(thick, 0); row < std::min(clear, height); row++) {
    const uint32_t share = (uint32_t)std::lround(255 * (1 - (row - thick + 0.5) / (clear - thick)));
    uint32_t *pixels = image + (int64_t)row * width;
    for (int32_t x = 0; x < width; x++) pixels[x] = mix(color, pixels[x], share);
  }
}

}
