# 轮速 PID 自动调参串口通信协议 (`PROTOCOL.md`)

本协议采用**ASCII 逗号分隔文本行**格式（默认波特率 `115200`，8N1，行尾 `\n` 或 `\r\n`），便于 STM32H743 MicroPython 端直接解析与调试。上位机会自动忽略不以协议关键字开头的普通 `print` 调试输出。

---

## 1. 小车 → 电脑（上行遥测与应答）

### 1.1 遥测帧 `DATA`（建议采样周期 10ms / 20ms）

```text
DATA,<ts_ms>,<wheel_id>,<target_vel>,<actual_vel>,<pwm_out>,<i_term>[,<p_term>,<d_term>]\n
```

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `ts_ms` | `int` | 是 | 小车单调毫秒时间戳（如 `time.ticks_ms()`） |
| `wheel_id` | `int` | 是 | 轮子编号（`0`, `1`, `2`, `3` ...） |
| `target_vel` | `float` | 是 | 目标轮速（单位自定，如编码器脉冲/周期、`rpm`、`m/s`） |
| `actual_vel` | `float` | 是 | 实际轮速（必须与 `target_vel` 单位一致） |
| `pwm_out` | `float` | 是 | 当前实际下发给电机的 PWM 占空比（如 `-10000` ~ `10000`） |
| `i_term` | `float` | 是 | 当前位置式 PID 积分项输出值 |
| `p_term` | `float` | 否 | 可选：比例项输出值（用于示波器叠加诊断） |
| `d_term` | `float` | 否 | 可选：微分项输出值（用于示波器叠加诊断） |

示例：
```text
DATA,12540,0,100.00,96.40,2310.5,2190.2\n
DATA,12550,0,100.00,98.10,2245.0,2201.8,38.0,5.2\n
```

### 1.2 可选应答与错误帧

- `ACK,<cmd>\n`：指令确认，例如 `ACK,PID,0`
- `ERR,<reason>\n`：错误上报，例如 `ERR,OVERCURRENT`

---

## 2. 电脑 → 小车（下行控制指令）

| 指令 | 说明 | 示例 |
| :--- | :--- | :--- |
| `WHEEL,<id>\n` | 切换当前调试与上报的轮子编号 | `WHEEL,0` |
| `MODE,<OPEN\|CLOSED\|STOP>\n` | 切换控制模式：开环 PWM / 闭环 PID / 停止 | `MODE,CLOSED` |
| `PID,<id>,<kp>,<ki>,<kd>\n` | 实时更新指定轮子的位置式 PID 参数（PI 模式下 `kd=0`） | `PID,0,22.500000,115.000000,0.000000` |
| `TARGET,<id>,<speed>\n` | 设置闭环目标速度 | `TARGET,0,100.0000` |
| `PWM,<id>,<duty>\n` | 设置开环 PWM 占空比（仅在 `OPEN` 模式下生效） | `PWM,0,2500.00` |
| `RESET_I,<id>\n` | 清空指定轮子积分累加器与上一次误差 | `RESET_I,0` |
| `STOP\n` | 全局急停：所有轮子 PWM 归零、目标归零并切回 `STOP` | `STOP` |

---

## 3. 位置式 PID 离散化约定（关键）

上位机界面中提供两种 **「小车端 PID 约定」** 选项，请确保与小车端代码一致，否则 `Ki` / `Kd` 会相差 `1/dt` 倍：

1. **按秒 `dt` 积分/微分（推荐，`dt_sec`）**：
   ```python
   err = target - actual
   p_term = kp * err
   i_term = clamp(i_term + ki * err * dt, -I_LIMIT, I_LIMIT)
   d_term = kd * (err - prev_err) / dt
   pwm = clamp(p_term + i_term + d_term, -PWM_LIMIT, PWM_LIMIT)
   prev_err = err
   ```
2. **按采样步长积分/微分（`per_tick`）**：
   ```python
   err = target - actual
   p_term = kp * err
   i_term = clamp(i_term + ki * err, -I_LIMIT, I_LIMIT)
   d_term = kd * (err - prev_err)
   pwm = clamp(p_term + i_term + d_term, -PWM_LIMIT, PWM_LIMIT)
   prev_err = err
   ```

---

## 4. STM32H743 MicroPython 对接参考片段

以下为小车端指令解析最小示例（可结合你现有的 `UART(2)`、`ticker`、`encoder`、`MOTOR_CONTROLLER` 使用）：

```python
def handle_uart_line(line):
    parts = line.strip().split(",")
    if not parts:
        return
    cmd = parts[0].upper()
    if cmd == "STOP":
        state["mode"] = "STOP"
        state["target"] = 0.0
        state["open_pwm"] = 0.0
        state["i_term"] = 0.0
        state["prev_err"] = 0.0
        motor.duty(0)
        uart.write("ACK,STOP\n")
    elif cmd == "WHEEL" and len(parts) >= 2:
        state["wheel"] = int(parts[1])
        uart.write(f"ACK,WHEEL,{state['wheel']}\n")
    elif cmd == "MODE" and len(parts) >= 2:
        state["mode"] = parts[1].upper()
        if state["mode"] == "STOP":
            state["target"] = 0.0
            state["open_pwm"] = 0.0
            state["i_term"] = 0.0
            motor.duty(0)
        uart.write(f"ACK,MODE,{state['mode']}\n")
    elif cmd == "PID" and len(parts) >= 5:
        state["kp"] = float(parts[2])
        state["ki"] = float(parts[3])
        state["kd"] = float(parts[4])
        uart.write(f"ACK,PID,{parts[1]}\n")
    elif cmd == "TARGET" and len(parts) >= 3:
        state["target"] = float(parts[2])
        uart.write(f"ACK,TARGET,{parts[1]}\n")
    elif cmd == "PWM" and len(parts) >= 3:
        state["open_pwm"] = float(parts[2])
        uart.write(f"ACK,PWM,{parts[1]}\n")
    elif cmd == "RESET_I" and len(parts) >= 2:
        state["i_term"] = 0.0
        state["prev_err"] = 0.0
        uart.write(f"ACK,RESET_I,{parts[1]}\n")
```
