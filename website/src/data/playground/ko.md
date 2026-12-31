# Maple Mono

> 코드·터미널·AI 대화를 위한 둥근 고정폭 글꼴.

## 체크리스트

- [x] 문자 구별: 0 / O, 1 / I / l, rn / m
- [x] 합자: => -> <- <=> === !== >= <= >>= ->>
- [ ] 태그: [TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 샘플

- 화살표: |----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 기호:   @agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 문자:   a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 숫자:   0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 너비 변형

| 너비 | 단위 | 추천 용도          |
| ---- | ---- | ------------------ |
| 표준 | 600u | 일상 코딩과 문서   |
| 좁게 | 550u | 분할 편집과 비교   |
| 슬림 | 500u | 터미널과 넓은 로그 |

```ts
// 입력을 검증하고 정렬 상태를 출력
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
```
