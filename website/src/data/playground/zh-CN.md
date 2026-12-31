# Maple Mono

> 为代码、终端与 AI 对话设计的圆角等宽字体。

## 检查清单

- [x] 清晰辨识：0 / O、1 / I / l 与 rn / m
- [x] 智能连字：=> -> <- <=> === !== >= <= >>= ->>
- [ ] 状态标签：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 字形样例

- 箭头：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 符号：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 字母：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 数字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 字宽变体

| 字宽 | 单位 | 适用场景           |
| ---- | ---- | ------------------ |
| 标准 | 600u | 日常编码与文档写作 |
| 紧凑 | 550u | 分屏编辑与代码对比 |
| 超窄 | 500u | 密集终端与宽表日志 |

```ts
// 校验输入并输出对齐状态
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
```
