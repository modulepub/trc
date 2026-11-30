import type { CustomRequestOptions, IResponse } from '@/http/types'
import { toLoginPage } from '@/utils/toLoginPage'
import { isBizGlobalMessageCode, isBizSuccess, isUnauthorizedBizCode, pickBizMessage } from './tools/bizResponse'

function resolveRequestToken() {
  return ''
}

export function http<T>(options: CustomRequestOptions) {
  // 1. 返回 Promise 对象
  return new Promise<T>((resolve, reject) => {
    const token = resolveRequestToken()
    const mergedHeader: Record<string, any> = {
      ...(options.header || {}),
    }
    // 小程序端偶发拦截器未注入 header 时，兜底在请求函数中补 token
    if (token) {
      mergedHeader.Authorization = mergedHeader.Authorization || `Bearer ${token}`
    }

    uni.request({
      ...options,
      header: mergedHeader,
      dataType: 'json',
      // #ifndef MP-WEIXIN
      responseType: 'json',
      // #endif
      // 响应成功
      success: async (res) => {
        const responseData = res.data as IResponse<T>
        const { code } = responseData

        // 检查是否是401错误（包括HTTP状态码401或业务码401）
        const isTokenExpired = res.statusCode === 401 || isUnauthorizedBizCode(code)

        if (isTokenExpired) {
          toLoginPage()
          return reject(res)
        }

        // 处理其他成功状态（HTTP状态码200-299）
        if (res.statusCode >= 200 && res.statusCode < 300) {
          if (isBizSuccess(code)) {
            return resolve(responseData.data)
          }

          const payload = responseData as Record<string, any>

          if (isBizGlobalMessageCode(code)) {
            if (!options.hideErrorToast) {
              uni.showToast({
                icon: 'none',
                title: pickBizMessage(payload),
              })
            }
            return reject(responseData)
          }

          // 其余业务码：不透传全局 toast，整包交给业务 catch
          return reject(responseData)
        }

        // 处理其他错误（非 2xx）
        !options.hideErrorToast
        && uni.showToast({
          icon: 'none',
          title: typeof res.data === 'object' && res.data
            ? pickBizMessage(res.data as Record<string, any>)
            : ((res.data as any)?.msg || '请求错误'),
        })
        reject(res)
      },
      // 响应失败
      fail(err) {
        uni.showToast({
          icon: 'none',
          title: '网络错误，换个网络试试',
        })
        reject(err)
      },
    })
  })
}

/**
 * GET 请求
 * @param url 后台地址
 * @param query 请求query参数
 * @param header 请求头，默认为json格式
 * @returns
 */
export function httpGet<T>(url: string, query?: Record<string, any>, header?: Record<string, any>, options?: Partial<CustomRequestOptions>) {
  return http<T>({
    url,
    query,
    method: 'GET',
    header,
    ...options,
  })
}

/**
 * POST 请求
 * @param url 后台地址
 * @param data 请求body参数
 * @param query 请求query参数，post请求也支持query，很多微信接口都需要
 * @param header 请求头，默认为json格式
 * @returns
 */
export function httpPost<T>(url: string, data?: Record<string, any>, query?: Record<string, any>, header?: Record<string, any>, options?: Partial<CustomRequestOptions>) {
  return http<T>({
    url,
    query,
    data,
    method: 'POST',
    header,
    ...options,
  })
}
/**
 * PUT 请求
 */
export function httpPut<T>(url: string, data?: Record<string, any>, query?: Record<string, any>, header?: Record<string, any>, options?: Partial<CustomRequestOptions>) {
  return http<T>({
    url,
    data,
    query,
    method: 'PUT',
    header,
    ...options,
  })
}

/**
 * DELETE 请求（无请求体，仅 query）
 */
export function httpDelete<T>(url: string, query?: Record<string, any>, header?: Record<string, any>, options?: Partial<CustomRequestOptions>) {
  return http<T>({
    url,
    query,
    method: 'DELETE',
    header,
    ...options,
  })
}

// 支持与 axios 类似的API调用
http.get = httpGet
http.post = httpPost
http.put = httpPut
http.delete = httpDelete

// 支持与 alovaJS 类似的API调用
http.Get = httpGet
http.Post = httpPost
http.Put = httpPut
http.Delete = httpDelete
