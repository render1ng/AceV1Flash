<a id="reproduce-the-results"></a>

# 复现结果

[English](../../../REPRODUCE.md) · 简体中文 · [日本語](../../ja/docs/REPRODUCE.md) · [한국어](../../ko/docs/REPRODUCE.md)

[评测结果](RESULTS.md)中的所有数据都可以用公开的提示词和评分工具重新测量。

| 项目 | 获取方式 |
| --- | --- |
| WildSongBench：提示词、确切输入、随机种子，以及 SongBench、PER、MuLan、AllMusicCaps 和 Q3O 的评分工具 | [m-a-p/WildSongBench](https://huggingface.co/datasets/m-a-p/WildSongBench)，参见[复现](https://huggingface.co/datasets/m-a-p/WildSongBench#reproduce-standard-yue2)一节 |
| ACE Music SongBench 提示词 | `acemusic examples --json`，即随项目提供的 [`acemusic/data/examples.json`](../../../../acemusic/data/examples.json) 中的 200 个示例 |
| SongEval | [ASLP-lab/SongEval](https://github.com/ASLP-lab/SongEval) |
| AudioBox Aesthetics (PQ) | [facebookresearch/audiobox-aesthetics](https://github.com/facebookresearch/audiobox-aesthetics) |
| 你电脑上的生成速度 | `acemusic profile`，参见[为你的电脑测速](PROFILE.md) |

对于 WildSongBench，按数据集的说明操作，并将生成步骤替换为 `acemusic run`：第 `i` 行提示词生成两首歌，随机种子分别为 `831001 + i` 和 `831019 + i`。

<a id="how-much-the-numbers-move"></a>

## 数值的波动幅度

- 相同的随机种子在 MLX、vLLM 和 C++ 上会生成不同的歌曲；请比较整个数据集上的均值。
- 对提示词重采样时，SongBench 均值的标准差约为 0.03，PER 的标准差约为 0.013。这个量级的差异可视为持平。
- YuE2 论文使用 YuE2 的早期解码器解码。同样的潜在表示用这个解码器解码，SongBench 得分约高 0.2；参见 [YuE2 的两个解码器](RESULTS.md#yue2s-two-decoders)。

<a id="wsb192-loop-comparison"></a>

### WSB192 循环对比

分别以循环深度 1、2 和 3 运行模型。每次运行都启用乐谱。对每条提示词，从两个候选结果中选择 PER 较低的一个；若 PER 相同，先按编辑次数、再按候选索引决定。所有指标都对同一份选定音频评分。PER 的计算方式为总编辑次数除以参考音素总数。估计不确定性时，对 192 条提示词的索引进行 10,000 次有放回重采样（随机种子为 20261208）。每次重采样中，各配置使用同一组抽样索引，并重新计算 PER 比值。报告第 2.5 和第 97.5 百分位数。计算提示词间的样本方差时，使用 191 个自由度。
