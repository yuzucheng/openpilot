// Native MNN OpenCL FP16 runner for C3 (Adreno 630) - adaptive single-model LANE offload.
#include <MNN/Interpreter.hpp>
#include <cmath>
#include <cstring>
#include <memory>
#include <mutex>

namespace {
using namespace MNN;

struct Slot {
  std::unique_ptr<Interpreter, decltype(&Interpreter::destroy)> net{nullptr, Interpreter::destroy};
  Session *session = nullptr;
  Tensor *input = nullptr;
  Tensor *out[2]{nullptr, nullptr};
  std::unique_ptr<Tensor> host;
  std::unique_ptr<Tensor> result[2];
  int in_elems = 0;
  int out_elems[2]{0, 0};

  bool init(const char *mnn_path, const char *cache_path, int n_in, int n_out0, int n_out1) {
    net.reset(Interpreter::createFromFile(mnn_path));
    if (!net) return false;
    if (cache_path && cache_path[0]) net->setCacheFile(cache_path);
    ScheduleConfig config;
    config.type = MNN_FORWARD_OPENCL;
    config.mode = MNN_GPU_TUNING_FAST;
    BackendConfig backend;
    backend.precision = BackendConfig::Precision_Low;
    backend.power = BackendConfig::Power_Normal;
    config.backendConfig = &backend;

    session = net->createSession(config);
    int backends[8] = {-1};
    if (!session || !net->getSessionInfo(session, Interpreter::BACKENDS, backends) ||
        backends[0] != MNN_FORWARD_OPENCL) return false;
    if (cache_path && cache_path[0]) net->updateCacheFile(session);

    input = net->getSessionInput(session, "images");
    if (!input) input = net->getSessionInput(session, nullptr);
    if (!input) return false;
    host.reset(new Tensor(input, Tensor::CAFFE));
    if (host->elementSize() != n_in) return false;
    in_elems = n_in;

    const char *names[2] = {"output0", "output1"};
    int expect[2] = {n_out0, n_out1};
    for (int i = 0; i < 2; i++) {
      out[i] = net->getSessionOutput(session, names[i]);
      if (!out[i]) return false;
      result[i].reset(new Tensor(out[i], Tensor::CAFFE));
      if (result[i]->elementSize() != expect[i]) return false;
      out_elems[i] = expect[i];
    }
    return true;
  }

  bool run(const float *in_buf, float *o0, float *o1) {
    if (!session || !in_buf || !o0 || !o1) return false;
    std::memcpy(host->host<float>(), in_buf, static_cast<size_t>(in_elems) * sizeof(float));
    if (!input->copyFromHostTensor(host.get())) return false;
    if (net->runSession(session) != NO_ERROR) return false;
    float *dst[2] = {o0, o1};
    for (int i = 0; i < 2; i++) {
      if (!out[i]->copyToHostTensor(result[i].get())) return false;
      const float *src = result[i]->host<float>();
      for (int k = 0; k < out_elems[i]; k++) if (!std::isfinite(src[k])) return false;
      std::memcpy(dst[i], src, static_cast<size_t>(out_elems[i]) * sizeof(float));
    }
    return true;
  }
};

std::unique_ptr<Slot> g_slots[4];
std::mutex g_locks[4];
}  // namespace

extern "C" {
int c3v_init(int id, const char *mnn_path, const char *cache_path, int in_elems, int out0_elems, int out1_elems) {
  if (id < 0 || id >= 4 || !mnn_path) return 0;
  std::lock_guard<std::mutex> lk(g_locks[id]);
  try {
    auto s = std::make_unique<Slot>();
    if (!s->init(mnn_path, cache_path, in_elems, out0_elems, out1_elems)) return 0;
    g_slots[id] = std::move(s);
    return 1;
  } catch (...) { return 0; }
}
int c3v_run(int id, const float *in_buf, float *out0, float *out1) {
  if (id < 0 || id >= 4) return 0;
  std::lock_guard<std::mutex> lk(g_locks[id]);
  if (!g_slots[id]) return 0;
  try { return g_slots[id]->run(in_buf, out0, out1) ? 1 : 0; } catch (...) { return 0; }
}
void c3v_close(int id) {
  if (id < 0 || id >= 4) return;
  std::lock_guard<std::mutex> lk(g_locks[id]);
  g_slots[id].reset();
}
}
