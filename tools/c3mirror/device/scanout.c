// Read-only C3 display capture with sequential DMA-BUF row copy and NEON NV12.
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
#ifdef __aarch64__
#include <arm_neon.h>
#endif

static int write_all(int fd, const uint8_t *buf, size_t len) {
  while (len > 0) {
    ssize_t n = write(fd, buf, len);
    if (n < 0) {
      if (errno == EINTR) continue;
      return -1;
    }
    buf += n;
    len -= (size_t)n;
  }
  return 0;
}

static int capture(int fd, uint32_t crtc, int width) {
  drmModeCrtc *c = drmModeGetCrtc(fd, crtc);
  if (!c) return 1;
  drmModeFB *fb = c->buffer_id ? drmModeGetFB(fd, c->buffer_id) : NULL;
  drmModeFreeCrtc(c);
  if (!fb || !fb->handle || fb->width != 1080 || fb->height != 2160 ||
      fb->bpp != 32 || fb->pitch < 4320 || fb->pitch > 8192) {
    if (fb) drmModeFreeFB(fb);
    return 2;
  }
  int dma;
  if (drmPrimeHandleToFD(fd, fb->handle, DRM_CLOEXEC, &dma)) {
    drmCloseBufferHandle(fd, fb->handle);
    drmModeFreeFB(fb);
    return 3;
  }
  drmCloseBufferHandle(fd, fb->handle);
  size_t len = (size_t)fb->pitch * fb->height;
  const uint8_t *data = mmap(NULL, len, PROT_READ, MAP_SHARED, dma, 0);
  close(dma);
  if (data == MAP_FAILED) {
    drmModeFreeFB(fb);
    return 4;
  }

  int height = width / 2;
  static uint8_t output[1920 * 960 * 3 / 2];
  static uint32_t tile[960][32];
  uint32_t line[1080];
  int sample[960];
  for (int x = 0; x < height; x++) sample[x] = x * 1080 / height;

#ifdef __aarch64__
  const uint8x8_t c66 = vdup_n_u8(66), c129 = vdup_n_u8(129), c25 = vdup_n_u8(25);
  const uint8x8_t c16 = vdup_n_u8(16), c128 = vdup_n_u8(128);
  const uint16x8_t u128 = vdupq_n_u16(128);
  const int16x8_t s128 = vdupq_n_s16(128);
#endif

  for (int y0 = 0; y0 < width; y0 += 32) {
    for (int j = 0; j < 32; j++) {
      // Sequential burst copy from uncached DMA-BUF into L1-resident line buffer.
      memcpy(line, data + (size_t)((y0 + j) * 2160 / width) * fb->pitch, 1080 * 4);
      for (int x = 0; x < height; x++) tile[height - 1 - x][j] = line[sample[x]];
    }
    for (int x = 0; x < height; x++) {
      uint8_t *luma = output + (size_t)x * width + y0;
#ifdef __aarch64__
      for (int j = 0; j < 32; j += 8) {
        uint8x8x4_t px = vld4_u8((const uint8_t *)&tile[x][j]);
        uint16x8_t y16 = vmlal_u8(vmlal_u8(vmlal_u8(u128, px.val[0], c66), px.val[1], c129), px.val[2], c25);
        vst1_u8(luma + j, vadd_u8(vshrn_n_u16(y16, 8), c16));
      }
      if (!(x & 1)) {
        uint8_t *uv = output + (size_t)width * height + (size_t)(x >> 1) * width + y0;
        for (int j = 0; j < 32; j += 16) {
          uint8x8x4_t p0 = vld4_u8((const uint8_t *)&tile[x][j]);
          uint8x8x4_t p1 = vld4_u8((const uint8_t *)&tile[x][j + 8]);
          int16x8_t r = vreinterpretq_s16_u16(vmovl_u8(vuzp1_u8(p0.val[0], p1.val[0])));
          int16x8_t g = vreinterpretq_s16_u16(vmovl_u8(vuzp1_u8(p0.val[1], p1.val[1])));
          int16x8_t b = vreinterpretq_s16_u16(vmovl_u8(vuzp1_u8(p0.val[2], p1.val[2])));
          int16x8_t u16 = vmlsq_n_s16(vmlsq_n_s16(vmlaq_n_s16(s128, b, 112), r, 38), g, 74);
          int16x8_t v16 = vmlsq_n_s16(vmlsq_n_s16(vmlaq_n_s16(s128, r, 112), g, 94), b, 18);
          uint8x8x2_t uv8;
          uv8.val[0] = vadd_u8(vreinterpret_u8_s8(vshrn_n_s16(u16, 8)), c128);
          uv8.val[1] = vadd_u8(vreinterpret_u8_s8(vshrn_n_s16(v16, 8)), c128);
          vst2_u8(uv + j, uv8);
        }
      }
#else
      for (int j = 0; j < 32; j++) {
        unsigned pixel = tile[x][j];
        unsigned r = pixel & 255, g = (pixel >> 8) & 255, b = (pixel >> 16) & 255;
        luma[j] = (uint8_t)(16 + ((66 * r + 129 * g + 25 * b + 128) >> 8));
      }
      if (!(x & 1)) {
        uint8_t *uv = output + (size_t)width * height + (size_t)(x >> 1) * width + y0;
        for (int j = 0; j < 32; j += 2) {
          unsigned pixel = tile[x][j];
          int r = pixel & 255, g = (pixel >> 8) & 255, b = (pixel >> 16) & 255;
          uv[j] = (uint8_t)(128 + ((-38 * r - 74 * g + 112 * b + 128) >> 8));
          uv[j + 1] = (uint8_t)(128 + ((112 * r - 94 * g - 18 * b + 128) >> 8));
        }
      }
#endif
    }
  }
  munmap((void *)data, len);
  drmModeFreeFB(fb);
  return write_all(STDOUT_FILENO, output, (size_t)width * height * 3 / 2) == 0 ? 0 : 5;
}

int main(void) {
  int fd = open("/dev/dri/card0", O_RDWR | O_CLOEXEC);
  if (fd < 0) return 6;
  drmModeRes *r = drmModeGetResources(fd);
  if (!r || r->count_crtcs < 1) return 7;
  uint32_t crtc = r->crtcs[0];
  drmModeFreeResources(r);
  uint8_t mode;
  while (read(STDIN_FILENO, &mode, 1) == 1) {
    if (mode < '0' || mode > '2') return 8;
    int rc = capture(fd, crtc, (int[]){1024, 1280, 1920}[mode - '0']);
    if (rc) {
      fprintf(stderr, "C3 display unavailable (%d, errno %d)\n", rc, errno);
      return rc;
    }
  }
  return 0;
}
