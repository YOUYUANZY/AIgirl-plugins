AIgirl 语音插件 · Windows x64 第三方软件
==========================================

插件自有代码适用根目录 LICENSE 中的 MIT 许可。本目录收录随语音插件分发的第三方软件说明。
模型权重和参考录音由使用者另行准备。使用 CosyVoice 3 或 Qwen3-TTS 时，需另行配置合成环境。下载的模型和工具各有许可。

一、转写、合成和音频处理

以下路径均相对于插件的 workers/audio/dependencies/。原包通告和作者信息保留在各自的 dist-info 目录。
原始发行文件、校验值和许可文本出处列于 SOURCES.txt。

• sherpa-onnx 和 sherpa-onnx-core 1.13.8
  通过 sherpa_onnx/lib/ 下的 C 和 C++ 库调用本机识别和合成引擎。
  Apache-2.0 全文见 sherpa_onnx-1.13.8.dist-info/licenses/LICENSE。
  https://github.com/k2-fsa/sherpa-onnx/tree/v1.13.8

• ONNX Runtime 1.28.2
  sherpa_onnx/lib/onnxruntime.dll 的产品版本为 1.28.2。
  Microsoft 的许可及第三方通告见 ONNX-Runtime-LICENSE.txt 和 ONNX-Runtime-ThirdPartyNotices.txt。

• NumPy 2.3.4
  NumPy、OpenBLAS 等通告见 numpy-2.3.4.dist-info/LICENSE.txt。
  numpy.libs/ 还包含 Microsoft Visual C++ 运行库 msvcp140。
  https://github.com/numpy/numpy/tree/v2.3.4

• PyAV 18.1.0
  Python 绑定的 BSD 三条款许可见 av-18.1.0.dist-info/licenses/LICENSE.txt。
  https://github.com/PyAV-Org/PyAV/tree/v18.1.0

二、发行包的 FFmpeg 音频构建

av.libs/ 的七个 FFmpeg 8.1.2 共享库由项目从上游源码重新构建，替换 PyAV wheel 自带的
通用库。保留 PyAV 扩展导入表所用的 DLL 名称。文件名后缀沿用原轮子的标识，实际文件
摘要见 av.libs/build.json。运行时还使用 MSYS2 UCRT64 的 libwinpthread-1.dll。

本构建用于读取声音、混音与重采样，没有启用视频编码器、网络协议或外部编解码库。
avdevice、swscale 等仍是 PyAV 导入时需要的动态链接接口。
FFmpeg 构建报告为 LGPL 2.1 或更新版本，详见 FFmpeg-LICENSE.txt 和 LGPL-2.1.txt。
另见 winpthreads.txt、GCC-runtime-exception.txt 和 SOURCES.txt 的构建说明。

本目录也保留开发环境中原始 PyAV wheel 的第三方通告。对应的视频库不在精简发行包内。
