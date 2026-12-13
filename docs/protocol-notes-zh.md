# MELRemo / PAR-40MAAC 协议笔记

[English](protocol-notes.md)

这份笔记来自 `PAR-40MAAC` 面板与 iPhone MELRemo 的 BLE HCI 抓包，仅记录目前实现需要的部分。

## GATT

已观察到的关键 handle：

- `0x0013`: firmware version read
- `0x0015`: software/model version read
- `0x0017`: request write without response
- `0x0019`: response notify
- `0x001a`: CCCD，写入 `0100` 开启 notify

设备 BLE 地址示例：

```text
28:e9:8e:xx:xx:xx
```

设备名称示例：

```text
M/RC_40MAAC_28E98EXXXXXX
```

## 帧格式

完整帧结构：

```text
length_le16 | message_id_u8 | payload | checksum_le16
```

其中：

- `length` 是 `message_id + payload + checksum` 的长度。
- `message_id` 递增并循环。
- `checksum` 是 `length + message_id + payload` 所有字节求和后取 16 位。
- 16 位字段使用 little-endian。

## 认证和会话

PIN 在认证请求中以四位显示数字的十六进制/BCD 风格放入 16 位 little-endian 字段。例如示例 PIN `1234` 表现为：

```text
34 12
```

常见认证/会话请求：

```text
0001 login
0003 session step
0401 session step
0403 logout step
0101 logout step
0103 logout step
0205 status request
0105 control request
```

## 状态与控制

状态请求示例：

```text
06 00 <id> 05 02 00 <checksum>
```

控制请求的 payload 与原 `hass-mitsubishi_matouch` 中的结构基本一致，可复用：

```text
0501 | request_flag | flags_a | flags_b | flags_c | operation_mode_flags | setpoints... | vane_fan_mode | 00 | 00
```

其中 setpoint 使用原项目的 Mitsubishi temperature adapter，即类似 `40 02` 表示 24.0。

## 已知限制

- 目前只用 `PAR-40MAAC` 实测验证。
- 其他 MELRemo 支持的面板可能还需要抓包确认。
- BLE 建链失败通常发生在协议层之前，需要先解决 ESPHome Bluetooth Proxy 与面板的距离、干扰或连接占用问题。

## 0.9.0 的协议验证

本项目参考 [cyaneous 的实现](https://github.com/cyaneous/hass-mitsubishi_matouch/tree/1b4f851c5240f12f00530ba994d747f77c0b6fd8)，以 PAR-40MAAC 的本地记录核对差异。以下偏移量均从响应 payload 的第 0 字节计起。

- 首次登录时，信息查询在 0 号会话结束后进行。顺序为 `0001 → 0003 → 0301 → 0005 → 0303 → 0401`。信息返回包含 6 字节头和 76 或 77 字节数据。实际样本为 82 字节，指示单目标自动、4 档手动风速、自动风速、0.5 ℃ 步长和 1 台室内机。风向字段为 0，所以不据此隐藏原风向选项。
- 已回放 34 次状态响应。字节 6 中的 `0x9A` 对应单设定温度的自动模式，关联的控制字节为 `0x99`。旧模式 `0x7A` 的解析保留。该样本只确认了自动模式切换，自动模式直接调温仍需现场核对。
- 字节 42 低 4 位按上游映射，1 预热、2 除霜、4 等待共用外机、5 制冷、6 制热、7 请求停压缩机。其余非零值保留原值。当前实机样本的该字段均为 0，未实测上述非零状态。位 4 至 6 仅作为水平风向原始诊断值。
- 响应结果 `0x02`、`0x08`、`0x0A` 分别作为会话重启、忙、认证错误处理。面板错误结果及末尾详情字节原样显示。连接失败、认证失败和按键菜单占用不等于空调硬件故障。

## 故障记录离线解码

仅输入已经剥离协议头、校验和及填充的 11 字节 g0 记录，可连续传入多条。不要传入完整蓝牙帧或认证记录。以下为上游测试向量，和用户设备无关。

```bash
python3 custom_components/mitsubishi_matouch/btmatouch/faults.py 01040044050018060f0d2d
```

示例解码为 E4、数字码 0004、地址 5 和面板本地时间 2024-06-15 13:45。空记录跳过，非法日期显示 null。在线历史数据的头部长度、索引方式和这款面板的实际响应尚未核实，因此不扫描任意数据猜测故障码。
