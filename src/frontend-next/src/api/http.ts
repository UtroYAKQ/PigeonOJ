// 统一请求封装（axios）：请求拦截器自动携带会话 Token，
// 响应拦截器处理后端 {code, message, data} 信封（见 docs/contracts.md §1）。
// code = 0 表示成功；非 0 抛 ApiError 并携带错误码 / 消息。

import axios, { AxiosError, type AxiosInstance } from 'axios'
import { i18n } from '@/i18n'
import type { Envelope } from '@/types'
import { captureSession, requireCurrentSession, SessionChangedError } from './session'

export { TOKEN_STORAGE_KEY } from './session'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

export class ApiError extends Error {
  readonly code: number
  readonly httpStatus?: number

  constructor(code: number, message: string, httpStatus?: number) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.httpStatus = httpStatus
  }
}

function translate(key: string, params?: Record<string, unknown>): string {
  return (
    i18n as unknown as {
      global: { t: (key: string, params?: Record<string, unknown>) => string }
    }
  ).global.t(key, params)
}

function readLocale(): string {
  // legacy:false 模式下 global.locale 是 ref（zh-CN / en-US），与 i18n/index.ts 的 setLocale 同步
  const global = (i18n as unknown as { global: { locale: { value: string } } }).global
  return global.locale.value
}

/** 信封体形状：code 必须为数值（docs/contracts.md §1） */
interface EnvelopeBody {
  code: number
  message?: string
  data?: unknown
}

function isEnvelopeBody(value: unknown): value is EnvelopeBody {
  return Boolean(value) && typeof value === 'object' && typeof (value as Envelope).code === 'number'
}

/** axios 实例：导出以便测试注入 adapter */
export const httpClient: AxiosInstance = axios.create({ baseURL: BASE_URL })

// Bind requests to the identity that owns this document and its forms.
const requestIdentities = new WeakMap<object, ReturnType<typeof captureSession>>()

function verifyResponse(config?: object) {
  const identity = config && requestIdentities.get(config)
  if (identity) requireCurrentSession(identity)
}

httpClient.interceptors.request.use((config) => {
  const identity = captureSession()
  const token = identity.token
  if (config.headers.Authorization && config.headers.Authorization !== `Bearer ${token}`) {
    throw new SessionChangedError()
  }
  if (token && !config.headers.Authorization) config.headers.Authorization = `Bearer ${token}`
  config.headers['Accept-Language'] = readLocale()
  requestIdentities.set(config, identity)
  config.signal ??= identity.signal
  return config
}, (error: unknown) => { throw error }, { synchronous: true })

httpClient.interceptors.response.use(
  (response) => {
    verifyResponse(response.config)
    // 二进制下载（responseType=blob）：直接透传，不做信封解包（附件无 {code,message,data} 结构）
    if (response.config.responseType === 'blob') {
      return response
    }
    const body: unknown = response.data
    if (!isEnvelopeBody(body)) {
      throw new ApiError(
        response.status,
        translate('app.badResponse', { status: response.status }),
        response.status,
      )
    }
    if (body.code !== 0) {
      throw new ApiError(body.code, body.message ?? '', response.status)
    }
    // 解包信封：后续调用方直接拿到 data 字段
    response.data = body.data
    return response
  },
  (error: AxiosError) => {
    if (error instanceof ApiError || error instanceof SessionChangedError) throw error
    verifyResponse(error.config)
    if (!error.response) {
      // 网络层异常（超时 / 断网 / DNS 失败）
      throw new ApiError(5000, translate('app.networkError'))
    }
    const { status, data } = error.response
    // blob 错误响应（下载接口的非 200）：服务端仍返回 JSON 信封，解出业务错误码
    if (data instanceof Blob && data.type.includes('application/json')) {
      return data.text().then((text) => {
        verifyResponse(error.config)
        const parsed: unknown = JSON.parse(text)
        if (isEnvelopeBody(parsed) && parsed.code !== 0) {
          throw new ApiError(parsed.code, parsed.message ?? '', status)
        }
        throw new ApiError(status, translate('app.badResponse', { status }), status)
      })
    }
    // 后端错误响应仍为信封结构时优先透出业务错误码
    if (isEnvelopeBody(data)) {
      if (data.code !== 0) {
        throw new ApiError(data.code, data.message ?? '', status)
      }
      throw new ApiError(status, translate('app.badResponse', { status }), status)
    }
    throw new ApiError(status, translate('app.badResponse', { status }), status)
  },
)

export interface RequestOptions {
  method?: string
  /** 对象由 axios 自动 JSON 序列化；FormData 自动走 multipart（boundary 由浏览器生成） */
  body?: unknown
  headers?: Record<string, string>
  timeout?: number
}

export async function request<T = unknown>(path: string, options: RequestOptions = {}): Promise<T> {
  const resp = await httpClient.request<T>({
    url: path,
    method: options.method ?? 'GET',
    data: options.body,
    headers: options.headers,
    timeout: options.timeout,
  })
  verifyResponse(resp.config)
  // 响应拦截器已校验 code=0 并解包信封
  return resp.data as T
}

/** multipart 上传统一入口：FormData 的 Content-Type 与 boundary 由 axios / 浏览器处理。 */
export function requestUpload<T = unknown>(
  path: string,
  data: FormData,
  options: Pick<RequestOptions, 'timeout'> = {},
): Promise<T> {
  return request<T>(path, { ...options, method: 'POST', body: data })
}

/** 类型化 API 请求入口：对象 body 自动 JSON 序列化。 */
export function apiRequest<T = unknown>(method: string, path: string, data?: unknown): Promise<T> {
  return request<T>(path, { method, body: data })
}

/** 二进制附件下载（如 FPS 导出）：携带会话 Token 请求 → 触发浏览器保存；
 * 文件名优先取响应 Content-Disposition，回退 fallbackName。 */
export async function downloadBinary(path: string, fallbackName: string): Promise<void> {
  const resp = await httpClient.get<Blob>(path, { responseType: 'blob' })
  verifyResponse(resp.config)
  const disposition = (resp.headers['content-disposition'] as string | undefined) ?? ''
  const match = /filename="([^"]+)"/.exec(disposition)
  const url = URL.createObjectURL(resp.data)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = match?.[1] ?? fallbackName
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
