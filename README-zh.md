# Mitsubishi MELRemo PAR-40MAAC for Home Assistant

[![许可证：MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[English](README.md)

这是一个用于 Home Assistant 的三菱电机有线面板蓝牙控制实验项目，目标是通过 MELRemo（也常被写作 MEL Remo）蓝牙协议控制空调。

本项目基于并借鉴了 [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch) 的 Home Assistant 集成框架，在实际 `PAR-40MAAC` 面板和 MELRemo iPhone 抓包基础上修正了底层帧格式，使其可通过 Home Assistant + ESPHome Bluetooth Proxy 控制空调。

项目由用户实际设备调试，并在 Codex 与 OpenAI 协助下完成协议分析、代码修正和文档整理。

## 免责声明

本项目主要用于学习、研究、互操作验证，以及对自有或已获授权设备进行自动化
控制；项目的使用与分发以文末 MIT 许可证为准。

本项目与 Mitsubishi Electric（三菱电机）及其关联公司不存在从属、授权、赞助或官方支持关系。Mitsubishi Electric、MELRemo、MEL Remo、MA Touch 等名称可能是其各自权利人的商标。

为避免使人误认为这是官方项目，本仓库不再把 Mitsubishi Electric 企业 Logo
作为 Home Assistant 集成品牌图片随项目发布。

请不要使用本项目访问、干扰、破坏、绕过安全控制或操作任何你不拥有且未获得明确授权的计算机系统、楼宇系统、暖通空调系统、蓝牙设备或网络。本项目无意攻击、侵入或损害三菱电机系统或任何第三方系统。

本项目按现状提供，不提供任何明示或默示担保。使用者需要自行确认当地法律法规、设备保修条款、楼宇管理要求和相关服务条款。空调控制可能影响舒适度、能耗和设备运行，请谨慎使用。

## 已验证设备

已验证：

- Mitsubishi Electric `PAR-40MAAC`
- BLE 名称形如 `M/RC_40MAAC_XXXXXXXXXXXX`
- MELRemo 可正常连接和控制的面板
- PIN 可通过面板显示，安装时填写自己面板上的 PIN

面板参考页面：

- [PAR-40MAA wall mounted controller - Mitsubishi Electric Australia](https://www.mitsubishielectric.com.au/product/par-40maa-wall-mounted-controller/)

可能兼容但未验证：

- `PAR-4*MA`
- `PAR-4*MAAC`
- 其他支持 MELRemo 的 Mitsubishi MA Touch / MA remote 面板

如果你的设备能被 MELRemo 搜到，并且 Home Assistant 能通过蓝牙看到 `0277df18-e796-11e6-bf01-fe55135034f3` 服务 UUID，可以尝试本项目。

## 项目结构

```text
custom_components/mitsubishi_matouch/  Home Assistant 自定义集成
esphome/                               ESP32-S3 蓝牙中继示例配置
tools/melremo_capture/                 iPhone + Mac 抓取 MELRemo BLE 日志的工具
docs/                                  开发日志、协议笔记和排障说明
```

说明：Home Assistant 内部 domain 仍保留为 `mitsubishi_matouch`，这是为了兼容原项目结构和 HA 配置入口；仓库名称和展示名称已改为 `Mitsubishi MELRemo PAR-40MAAC`。

## 安装方式

### 方式一：手动安装

把 `custom_components/mitsubishi_matouch` 复制到 Home Assistant 配置目录：

```bash
cp -R custom_components/mitsubishi_matouch /config/custom_components/
```

然后重启 Home Assistant。

### 方式二：HACS 自定义仓库

在 HACS 中添加自定义仓库：

```text
https://github.com/yewenkai/ha-mitsubishi-melremo-par40maac
```

类别选择 `Integration`。

## 使用 ESPHome 蓝牙中继

如果 Home Assistant 主机离空调面板较远，可以使用 ESP32-S3 作为 Bluetooth Proxy。

本项目提供示例：

```text
esphome/esp32-s3-dongle.yaml
esphome/secrets.yaml.example
```

硬件可以选择常见的 ESP32-S3 Dongle 开发板，这类硬件可在淘宝购买。建议把 ESP32-S3 放在面板 0.5-1 米范围内，减少 BLE 建连失败。

ESPHome 核心配置如下：

```yaml
esp32_ble_tracker:
  scan_parameters:
    active: true

bluetooth_proxy:
  active: true
```

固件编译和刷机可以走 ESPHome 官方推荐的 Docker / Dashboard 路径，也可以用 conda 创建本地虚拟环境后执行 `esphome compile` 和 `esphome upload`。详细步骤见 [ESPHome 配置说明](esphome/README-zh.md) 和 [ESPHome 蓝牙中继说明](docs/esphome-bluetooth-proxy-zh.md)。

不要把真实 `secrets.yaml` 提交到仓库。

## 添加设备

1. 关闭手机上的 MELRemo，避免同时连接面板。
2. 在面板上显示当前 PIN。
3. 确保面板处于主显示或状态显示。
4. 在 Home Assistant 中添加 `Mitsubishi MELRemo PAR-40MAAC`。
5. 选择或输入面板 MAC 地址。
6. 输入当前 PIN。

如果 PIN 改过，请以面板当前显示为准。

要接入 Apple 家庭？在 [HomeKit Bridge 配置](#homekit-bridge)中选择 `climate` 域。

## 支持的控制功能

Home Assistant 中的 climate 实体目前支持：

- 开关及运行模式：自动、制热、制冷、除湿、送风
- 制热和制冷设定温度。自动模式按设备能力显示单一设定温度或温度上下限
- 风速：自动、静音、低、中、高
- 风向：自动、固定位置 1～5、摆动

## 升级和连接设置（0.11.0）

升级前将原集成目录备份到 `custom_components` 之外，替换整个 `mitsubishi_matouch` 目录并重启 Home Assistant。首次升级会为旧条目开启蓝牙长连接，包括原先已关闭长连接的面板。保留 PIN、实体 ID、轮询间隔和其他选项。之后可为每台设备单独关闭长连接，重启后仍保留选择。

- 新建条目默认开启长连接、自适应错峰轮询和控制后复用。开启自适应轮询时，开机沿用设置的间隔，关机后每 30 秒读取一次，控制后约 5 秒复查。关闭自适应轮询后，开关机均使用设定间隔。
- 控制请求会唤醒正在等待错峰的轮询，由控制回读更新状态。已开始的蓝牙通信需要先结束。仅打开苹果「家庭」不会触发集成发送开机指令。
- 后台首次连接失败或超时时，若上次成功读取距今不足 90 秒，空调实体暂时保留读数并标记 `state_cached: true`。连续第二次失败即不可用。认证失败、面板报错和控制失败不使用此缓冲。通信故障按 5、10、20、40、80、160、300 秒重试，最长间隔 300 秒。
- 控制后复用连接：控制回读后保留 60 秒，下一次控制重新计时，普通轮询不续期。期间可能占用手机 App 的连接。原长连接选项优先，若要混合模式请关闭长连接。

新增「最近成功通信的蓝牙适配器」（仅在回读时能确认唯一槽位时显示）和「近 24 小时通信成功率」。一次完整刷新算一次，写入是否生效另看控制结果。下载诊断可查看成功通信平均耗时和 P95、样本数、断连数、最近一次建连/登录/写入/读取耗时及加载以来观察到的适配器切换次数。重载或重启清空内存统计，不导出适配器地址。

在「设置 → 设备与服务 → Mitsubishi MELRemo PAR-40MAAC → 配置」中为每台面板选择设置。保存会重新加载这台面板。

| 选项 | 默认值 | 说明 |
|---|---|---|
| 保持蓝牙长连接 | 开启 | 启用后复用已认证连接，空闲时约每 8 秒读取一次只读特征。无轮询约 75 秒后释放。长连接占用一个蓝牙槽位，可能影响 MELRemo 手机 App。 |
| 轮询间隔 | 10 秒 | 可设 5 至 60 秒。通信失败后逐步延长，最多 300 秒。连接恢复后回到设定间隔。 |
| 启动时读取面板能力 | 开启 | 在首次登录期间单独读取一次。根据结果调整模式、温度步长、风速和风向列表。探测失败时回退至普通登录。无法确认风向能力时保留原有选项。 |

如果连接槽位不足，可在部分面板关闭长连接。每次重新建链时询问 Home Assistant 当前可用的蓝牙路径。重连后只核对面板状态，不补发旧指令。

## 控制确认和诊断

- 集成用 0.1 秒合并连续操作，同一设置以最后一次输入为准。初次读取和控制预算为 45 秒，后续后台读取预算为 10 秒，清理连接可能额外耗时。首次回读不符时，等 0.5 秒再读一次。写入丢失响应时，在剩余时间内尝试一次只读重连。
- 设备诊断区显示最近控制结果、最近成功通信时间、耗时、失败次数、广播信号、意外断开次数和能力识别状态。可选的蓝牙广播来源默认禁用，它可能与实际连接路径不同。下载诊断文件可查看模式、风速档位、温度步长和室内机数量，不包含 PIN。
- “面板运行状态”来自状态帧。面板明确上报时，优先显示预热、除霜、等待共用外机、制冷、制热或请求停压缩机。“正常（未细分）”不代表压缩机正在运行。空调实体属性 `action_source` 的 `panel` 表示面板上报，`mode` 表示送风模式，`estimate` 表示温度推算，`unknown` 表示无法判断。按实际压缩机状态做自动化前，应另行核实。
- “面板响应码”显示最近一次通信的协议结果。`0x00` 表示通信成功，`0x09` 有可能只是面板停留在菜单中。先退出菜单、查看面板屏幕。相同的面板错误持续至少 3 分钟且再次收到时，“面板持续报错”才会触发。蓝牙中断时该诊断不可用，通信恢复后自动清除。请勿直接把协议响应码当作 E4 等维修代码。
- 真实故障历史的响应边界尚未在 PAR-40MAAC 上验证。0.9.0 提供[离线故障记录解码](docs/protocol-notes-zh.md#故障记录离线解码)，不会向设备发出未经验证的维修请求。

## 实际应用场景

空调接入 Home Assistant 并形成 climate 实体后，可以继续和 Home Assistant 的其他集成、自动化能力配合使用。

### HomeKit Bridge

> 在 Home Assistant 配置 HomeKit Bridge 时，请勾选 `climate`（温控）域。空调的开关、风速和温度都由同一个 `climate` 实体控制。只勾选 `switch`（开关）或 `fan`（风扇）会找不到这台空调。

1. 打开「设置 → 设备与服务 → 实体」，搜索空调名称，记下以 `climate.` 开头的实体 ID，例如 `climate.mitsubishi_aircon`。
2. 在「设置 → 设备与服务」中添加 HomeKit Bridge，或打开已有桥接的配置。在要包含的域中勾选 `climate`，保留其他已选域。
3. 如果只想共享这一台空调，请在桥接配置中使用「包含」模式，选中上一步查到的实体。若使用「排除」模式，请确保这台空调未被勾选排除。

保存配置后，如果是新桥接，请按[官方配对步骤](https://www.home-assistant.io/integrations/homekit/)将桥接添加到 Apple 家庭。打开“家庭”App，按房间和名称查找空调。配件可能显示为空调或恒温器，`climate` 是 Home Assistant 中的域名。

### Siri 和 Apple 家庭

在“家庭”App 中确认空调名称后，就可以对 Siri 说“打开主卧空调”或“关闭主卧空调”。请使用你在 App 中设置的名称。

Home Assistant 里的 climate 实体支持把风速设置为 `auto`，但 Apple 家庭 App 的空调控制界面通常不会把“自动风速”作为可选项显示出来。若需要在 Apple 家庭里一键触发自动风速，建议在 Home Assistant 中创建脚本，再把脚本通过 HomeKit Bridge 暴露成 Apple 家庭中的场景或开关：

```yaml
script:
  mitsubishi_set_auto_fan:
    alias: 三菱空调自动风速
    sequence:
      - service: climate.set_fan_mode
        target:
          entity_id: climate.mitsubishi_aircon
        data:
          fan_mode: auto
```

把 `climate.mitsubishi_aircon` 替换成你的空调实体 ID。之后在 HomeKit Bridge 中包含这个 `script.mitsubishi_set_auto_fan`，即可在 Apple 家庭中通过场景或 Siri 间接设置自动风速。

如果家里有 Apple TV、HomePod 等 Apple 家庭中枢，iPhone 上的“家庭”App 通常可以通过 Apple 的 HomeKit 远程访问能力，在外面控制家中的空调。另一种方式是安全地把 Home Assistant 暴露到公网，例如通过 VPN、HTTPS 反向代理或其他可信远程访问方案，然后在外面通过 Home Assistant 控制空调。

不要在缺少认证、HTTPS 和网络防护的情况下直接把 Home Assistant 暴露到公网。

### 简单温度自动化

本项目也可以和已经接入 Home Assistant 的温度传感器配合，例如米家温度计，用来做一些简单的舒适度自动化。

例如：

- 当 iPhone 被判断为在家、当前是夜间，并且房间温度持续一段时间高于设定阈值时，Home Assistant 可以自动打开空调，避免睡觉时被热醒。
- 打开空调的同时，也可以自动关闭已经接入 Home Assistant 的米家电风扇或其他电风扇。
- 如果房间温度持续一段时间低于设定阈值，也可以自动关闭空调，不过这个规则不一定每个家庭都需要。

这些自动化只是示例。实际使用时需要根据房间大小、传感器位置、空调响应速度和个人体感，调整温度阈值、持续时间和安全条件。

## 已修复的关键协议问题

原项目框架可复用，但在 `PAR-40MAAC` 实测中发现底层帧格式与代码不完全一致：

- 帧长度为 16 位 little-endian。
- 请求 message type 为 16 位 little-endian。
- PIN 为 16 位 little-endian。
- CRC/checksum 为 16 位求和 little-endian。
- 状态响应、控制响应通过 notify 特征返回。

本项目据 MELRemo 抓包修正了这些差异。

## 抓包与协议分析

如果遇到未支持面板，可以用 iPhone + Mac 抓取 MELRemo 与面板的 BLE 通讯：

```bash
brew install libimobiledevice
tools/melremo_capture/start_ios_ble_capture.sh
tools/melremo_capture/extract_att.sh captures/melremo/example.pcap > captures/melremo/att.tsv
tools/melremo_capture/decode_frames.py captures/melremo/att.tsv > captures/melremo/frames.txt
```

注意：抓包文件可能包含设备地址、PIN 或其他隐私信息，默认不要公开上传。

## 相关项目

本项目属于 Mitsubishi Electric MELRemo / MA Remote 蓝牙本地控制路线，区别于 MELCloud 云端控制、CN105 主板串口控制和红外遥控方案。

- [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch)：本项目直接借鉴并修改的 Home Assistant 集成框架，面向 Mitsubishi MA Touch BLE thermostats。
- [Home Assistant MELCloud](https://www.home-assistant.io/integrations/melcloud/)：官方 Home Assistant 集成，适用于 MELCloud enabled devices，依赖 MELCloud 生态。
- [pymitsubishi/homeassistant-mitsubishi](https://github.com/pymitsubishi/homeassistant-mitsubishi)：面向 MAC-577IF-2E / MAC-587 Wi-Fi adapter 的本地网络控制方案。
- [echavet/MitsubishiCN105ESPHome](https://github.com/echavet/MitsubishiCN105ESPHome)：通过 ESPHome + CN105 串口直连空调内机主板的方案。
- 红外遥控方案：如 [BroadLink](https://www.home-assistant.io/integrations/broadlink/) / ESPHome IR，部署简单，但通常无法可靠读取空调真实状态。

本项目的重点是：在不拆内机、不依赖 MELCloud 的情况下，通过 MELRemo 蓝牙协议接入支持 BLE 的 MA Remote 面板，并将其暴露为 Home Assistant climate 实体。

## 排障要点

- `ESP_GATT_CONN_FAIL_ESTABLISH` 通常是 BLE 建链失败，优先调整 ESP32-S3 与面板距离。
- MELRemo 和 Home Assistant 不要同时连接面板。
- 面板需要停留在主显示或状态显示。
- 如果提示 PIN 错误，重新在面板上查看当前 PIN。
- 如果能连接但不能控制，开启 `custom_components.mitsubishi_matouch` debug 日志并查看请求类型和响应。发送日志省略原始帧，以免泄露 PIN。分享日志前请遮盖设备地址。

## 致谢

本项目基于 MIT 协议项目 [cyaneous/hass-mitsubishi_matouch](https://github.com/cyaneous/hass-mitsubishi_matouch) 修改而来，保留原项目授权声明。

感谢原作者提供 Home Assistant 集成框架、实体模型、蓝牙发现和控制结构。本项目主要补充 `PAR-40MAAC` / MELRemo 实测协议修正、ESPHome Bluetooth Proxy 使用说明和抓包工具。

## MIT 许可证

本项目以 [MIT License](LICENSE) 发布，并在仓库中保留
`cyaneous/hass-mitsubishi_matouch` 原项目的版权与许可证声明。
