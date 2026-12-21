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
  av.libs/ 中的动态库分别适用以下条款。
  https://github.com/PyAV-Org/PyAV/tree/v18.1.0

二、FFmpeg 与视频编码库

本插件通过 PyAV 使用 FFmpeg 解码和重采样音频。随包的 avcodec、avdevice、avfilter、avformat、
avutil、swresample 和 swscale 动态库来自 FFmpeg 8.1.2。详见 FFmpeg-LICENSE.txt、
LGPL-2.1.txt、LGPL-3.0.txt、GPL-2.0.txt 和 GPL-3.0.txt。

PyAV 的 Windows 构建还带有 x264 和 x265。两个库的许可原文见 x264-COPYING.txt 和
x265-COPYING.txt。x264 的上游修订为 b35605ac。x265 的动态库版本为 4.2+1-e444744。
对应项目分别为 VideoLAN x264 和 MulticoreWare x265。
https://www.videolan.org/developers/x264.html
https://www.x265.org/

本批 avutil 动态库报告 LGPL v3 或更新版本，构建选项中同时启用了 libx264 和 libx265。
上游 FFmpeg 构建补丁调整了这两个库的许可分类检查。单凭运行时标记不能确定整组二进制的分发条件。
相关源码版本、补丁和构建说明见 SOURCES.txt。重新分发时请一并核对每个组件的许可与源码。
https://ffmpeg.org/legal.html
https://github.com/PyAV-Org/PyAV/issues/2270

三、av.libs/ 中的其他库

音频
  libmp3lame 3.100    LAME-COPYING.txt     https://lame.sourceforge.io/
  libopencore-amrnb、libopencore-amrwb 0.1.6    opencore-amr.txt
  libopus 1.6.1    Opus.txt

图像、视频与硬件接口
  libdav1d 1.5.3    dav1d.txt
  libSvtAv1Enc 4.1.0    SVT-AV1.txt、SVT-PATENTS.txt
  libvpx 1.16.0    libvpx.txt、libvpx-PATENTS.txt
  libwebp、libwebpmux、libsharpyuv 1.6.0    libwebp.txt、libwebp-PATENTS.txt
  libvpl 2.16.0    libvpl.txt

通用运行库
  zlib 1.3.2    zlib.txt
  GNU libiconv 1.19    LGPL-2.1.txt    https://www.gnu.org/software/libiconv/
  libgcc_s_seh、libstdc++    GPL-3.0.txt、GCC-runtime-exception.txt
  libwinpthread    winpthreads.txt

上列版本来自随包库的版本信息与上游构建清单。工具链运行库的具体发行修订和补丁仍需结合原构建记录核对。
