import api from './index'

export const paymentApi = {
  async getPlans() {
    return api.get('/payment/plans')
  },

  async createOrder(plan, period, description = '', channel = 'wechat') {
    return api.post('/payment/create-order', {
      plan: plan,
      period: period,
      description: description,
      channel: channel,
    })
  },

  async getOrders() {
    return api.get('/payment/orders')
  },

  async getOrder(orderId) {
    return api.get(`/payment/orders/${orderId}`)
  },

  async queryOrder(orderId) {
    return api.post(`/payment/orders/${orderId}/query`)
  },

  async closeOrder(orderId) {
    return api.post(`/payment/orders/${orderId}/close`)
  },

  async mockPay(orderId) {
    return api.post(`/payment/orders/${orderId}/mock-pay`)
  },

  async refundOrder(orderId, reason = '') {
    return api.post(`/payment/orders/${orderId}/refund`, { reason: reason })
  },

  async listRefunds(orderId) {
    return api.get(`/payment/orders/${orderId}/refunds`)
  },

  async queryRefund(orderId, refundId) {
    return api.post(`/payment/orders/${orderId}/refunds/${refundId}/query`)
  },
}

export default paymentApi
