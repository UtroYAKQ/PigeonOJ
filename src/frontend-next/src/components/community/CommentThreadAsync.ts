import { defineAsyncComponent } from 'vue'

/**
 * 评论组件按需加载：内部依赖 tiptap 全家桶（约 440KB），
 * 只在页面真正渲染评论区时才下载，避免题解/广场详情等页面首屏连带加载。
 */
export default defineAsyncComponent(() => import('./CommentThread.vue'))