# Maple Mono

> コード・ターミナル・AI 対話のための丸みのある等幅フォント。

## チェックリスト

- [x] 明瞭な識別：0 / O、1 / I / l と rn / m
- [x] リガチャ：=> -> <- <=> === !== >= <= >>= ->>
- [ ] タグ：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## サンプル

- 矢印：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 記号：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 文字：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 数字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## バリアント

| 字幅 | 単位 | 適した用途       |
| ---- | ---- | ---------------- |
| 標準 | 600u | 日常開発と文書   |
| 狭い | 550u | 分割編集と差分   |
| 極細 | 500u | 端末とワイドログ |

```ts
// 入力を検証して整列状態を出力
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
```
