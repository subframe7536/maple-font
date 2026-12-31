# Maple Mono

> Rounded monospace for code, terminals, and AI notes.

## Checklist

- [x] Smooth reading rhythm with clear 0 / O and 1 / I / l
- [x] Smart ligatures => -> <- <=> === !== >= <= >>= ->>
- [ ] Review tags: [TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## Specimens

- Arrows:   |----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- Symbols:  @agent  $HOME  &  %  Q  0xA12  8070  || && ??
- Letters:  a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- Digits:   0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## Variants

| Width   | Units | Best For                    |
| ------- | ----- | --------------------------- |
| Default | 600u  | Daily coding & prose notes  |
| Narrow  | 550u  | Split editors & diffs       |
| Slim    | 500u  | Dense terminals & wide logs |

```ts
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
```
