# Maple Mono

> 為程式碼、終端機與 AI 對話設計的圓角等寬字型。

## 檢查清單

- [x] 清晰辨識：0 / O、1 / I / l 與 rn / m
- [x] 智慧連字：=> -> <- <=> === !== >= <= >>= ->>
- [ ] 狀態標籤：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 字形範例

- 箭頭：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 符號：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 字母：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 數字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 字寬變體

| 字寬 | 單位 | 適用場景           |
| ---- | ---- | ------------------ |
| 標準 | 600u | 日常編碼與文件寫作 |
| 緊湊 | 550u | 分割編輯與差異比對 |
| 超窄 | 500u | 密集終端與寬表日誌 |

```ts
// 驗證輸入並輸出對齊狀態
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
```
