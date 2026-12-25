# AcquisitionGapAtlas · 时序瓦片缺测图谱

![真实合成样例结果](assets/demo.svg)

Python 3.11+，纯标准库，无需 GPU 或 API 密钥。本地运行：

```bash
python -m pip install .
acquisitiongapatlas examples/clean.json
acquisitiongapatlas examples/flagged.json --json
```

输出 JSON 中的 summary 是摘要、details 是具体结果；退出码 0 为通过、1 为发现问题、2 为输入有误。示例和实际结果均在 examples/。
输入字段和方法边界见 [英文完整 README](README.md)。测试命令：`python -m unittest discover -s tests -v`。
