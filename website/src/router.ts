/// <reference types="solid-file-router/client" />

import type { FileRouterOptions } from 'solid-file-router'
import { createFileRouter } from 'solid-file-router'

import { ROUTER_BASE } from './lib/base-path'

const routerOptions = ROUTER_BASE
  ? ({ router: { base: ROUTER_BASE } } as FileRouterOptions)
  : undefined

export const Router = createFileRouter(routerOptions)
