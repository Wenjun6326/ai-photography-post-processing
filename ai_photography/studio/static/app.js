/* AI Photography Studio · 本地调色台前端逻辑
 *
 * 约束：
 * - 原生 JS，无框架 / 无 CDN / 无构建；所有 /api/* 请求带 X-Studio-Token；
 * - 所有来自服务端 / 用户的文本一律通过 textContent 或 DOM API 写入，不拼接 HTML；
 * - 单页状态集中在 state：会话（原图）、渲染结果、导出、对比视图与配置；
 * - 预览渲染单飞（同一时刻最多一个 in-flight /api/render 请求）；拖动滑杆时
 *   debounce 约 350ms，只保留“最新待发配置”，当前请求结束后再发一次；
 * - 导出期间暂停预览渲染（参数锁定），导出结束后按需补渲染；
 * - 导出按当前配置 POST /api/export，blob + a[download]；下载文件名优先取
 *   Content-Disposition，缺失时回退为 studio_<主名>_edited.<ext>。
 */
(() => {
  'use strict';

  // ------------------------------------------------------------------
  // 常量
  // ------------------------------------------------------------------

  const TOKEN_PLACEHOLDER = '__STUDIO_TOKEN__';
  const ALLOWED_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'bmp', 'tif', 'tiff'];
  const DEBOUNCE_MS = 350;

  const FALLBACK_LIMITS = {
    max_upload_bytes: 64 * 1024 * 1024,
    max_image_pixels: 64000000,
    max_image_side: 16384,
    max_sessions: 32,
    max_temp_bytes: 256 * 1024 * 1024,
    max_concurrent_renders: 2,
    preview_max_side: 1200,
    preview_quality: 86,
    export_jpeg_quality: 95,
  };
  const FALLBACK_PREFERENCE_FIELDS = ['saturation', 'contrast', 'warmth', 'glow', 'foliage', 'sunlight'];
  const FALLBACK_PREFERENCE_LIMIT = 0.5;
  const FALLBACK_STRENGTH_RANGE = [0, 1.5];
  const STRENGTH_DEFAULT = 1.0;
  const EXPORT_QUALITY_MIN = 80;
  const EXPORT_QUALITY_MAX = 100;

  const CLARITY_DEFAULT = { enabled: false, strength: 0.3, radius: 0.02 };
  const CLARITY_BOUNDS = {
    strength: [0, 1],
    radius: [0.003, 0.08],
  };
  const SPLIT_TONE_DEFAULT = {
    enabled: false,
    strength: 0.45,
    shadow_hue: 220,
    shadow_tint: 0.35,
    highlight_hue: 45,
    highlight_tint: 0.35,
    balance: 0,
  };
  const SPLIT_BOUNDS = {
    strength: [0, 1],
    shadow_hue: [0, 360],
    shadow_tint: [0, 1],
    highlight_hue: [0, 360],
    highlight_tint: [0, 1],
    balance: [-1, 1],
  };
  const SPLIT_KEYS = ['strength', 'shadow_hue', 'shadow_tint', 'highlight_hue', 'highlight_tint', 'balance'];

  const COMPARE_MODES = ['result', 'source', 'split'];
  const IMAGE_DATA_PREFIXES = ['data:image/jpeg;base64,', 'data:image/png;base64,', 'data:image/webp;base64,'];

  const ERROR_TITLES = {
    meta: '配置加载失败',
    upload: '上传失败',
    render: '渲染失败',
    export: '导出失败',
    general: '操作未完成',
  };

  const PREFERENCE_LABELS = {
    saturation: '自然饱和度',
    contrast: '柔和对比',
    warmth: '暖度',
    glow: '柔光辉光',
    foliage: '植被增强',
    sunlight: '阳光光感',
  };
  const PREFERENCE_HINTS = {
    saturation: '自然饱和度：低彩多提、高彩克制，保护暖色 / 肤色',
    contrast: '柔和对比：中段对比，不压死黑',
    warmth: '暖度：白平衡偏暖 / 偏冷',
    glow: '柔光辉光强度',
    foliage: '已有黄绿 / 绿色增强',
    sunlight: '程序化阳光光感增强（不添加光源实体）',
  };

  const MASK_ROLE_LABELS = {
    defined_region: '应更清晰区域',
    subject: '主体',
    foreground: '前景',
    building: '建筑',
    sky: '天空',
    plant: '植被',
  };

  const ACCOUNT_TYPE_FALLBACK = {
    personal: '本人运营（个人作品流）',
    joint: '联合运营（两位摄影师共同账号）',
    memorial: '纪念 / 分享页面（非本人运营）',
    foundation: '官方基金会 / 档案机构',
    platform: '平台 / 策展账号',
  };

  // 52 项风格度量：键名与 substyles/profile.py 的 METRIC_INFO 一致。
  const METRIC_LABELS = {
    'tone.mean_luminance': '平均亮度',
    'tone.median_luminance': '亮度中位数',
    'tone.std_luminance': '亮度标准差',
    'tone.luminance_p01': '亮度 P01（黑位参考）',
    'tone.luminance_p05': '亮度 P05（暗部开口）',
    'tone.luminance_p25': '亮度 P25（暗部下界）',
    'tone.luminance_p75': '亮度 P75（亮部下界）',
    'tone.luminance_p95': '亮度 P95（高光位置）',
    'tone.luminance_p99': '亮度 P99（高光余量）',
    'tone.shadow_fraction': '暗部面积（< 0.25）',
    'tone.midtone_fraction': '中间调面积（0.25–0.75）',
    'tone.highlight_fraction': '高光面积（≥ 0.75）',
    'tone.deep_shadow_fraction': '死黑面积（< 0.02）',
    'tone.clipped_dark_fraction': '暗部通道裁切（通道 = 0）',
    'tone.clipped_bright_fraction': '高光通道裁切（通道 = 1）',
    'tone.dynamic_range': '动态范围（P99 − P01）',
    'tone.shadow_span': '暗部跨度（P25 − P05）',
    'tone.highlight_span': '高光跨度（P95 − P75）',
    'tone.tonal_entropy_bits': '影调熵（bits）',
    'clarity.detail_energy_fine': '细尺度细节能量',
    'clarity.detail_energy_coarse': '粗尺度局部对比',
    'clarity.detail_energy_shadow': '暗部细节能量',
    'clarity.detail_energy_midtone': '中间调细节能量',
    'clarity.detail_energy_highlight': '高光细节能量',
    'clarity.detail_share_shadow': '暗部细节占比',
    'clarity.detail_share_midtone': '中间调细节占比',
    'clarity.detail_share_highlight': '高光细节占比',
    'clarity.center_detail_energy': '中央细节能量',
    'clarity.periphery_detail_energy': '外围细节能量',
    'clarity.center_periphery_detail_ratio': '中央 / 外围细节比',
    'clarity.mask_coverage': '蒙版覆盖率（需蒙版）',
    'clarity.mask_detail_energy': '蒙版内细节能量',
    'clarity.nonmask_detail_energy': '蒙版外细节能量',
    'clarity.mask_detail_ratio': '蒙版内外细节比',
    'color.mean_chroma': '平均彩度',
    'color.chroma_std': '彩度标准差',
    'color.chroma_p95': '彩度 P95',
    'color.colored_fraction': '有色像素占比（C ≥ 0.03）',
    'color.monochrome': '黑白 / 近黑白',
    'color.warm_area_fraction': '暖色面积',
    'color.cool_area_fraction': '冷色面积',
    'color.neutral_area_fraction': '中性面积',
    'color.other_hue_area_fraction': '其他色相面积',
    'color.warm_cool_area_ratio': '暖 / 冷面积比',
    'color.warm_cool_balance': '冷暖面积平衡',
    'color.warm_highlight_fraction': '高光暖色占比',
    'color.cool_highlight_fraction': '高光冷色占比',
    'color.warm_shadow_fraction': '暗部暖色占比',
    'color.cool_shadow_fraction': '暗部冷色占比',
    'color.hue_entropy_bits': '色相熵（bits）',
    'color.hue_entropy_normalized': '归一化色相熵',
    'color.dominant_hue_degrees': '主色相（度）',
  };

  const METRIC_ORDER = [
    'tone.mean_luminance', 'tone.median_luminance', 'tone.std_luminance',
    'tone.luminance_p01', 'tone.luminance_p05', 'tone.luminance_p25',
    'tone.luminance_p75', 'tone.luminance_p95', 'tone.luminance_p99',
    'tone.shadow_fraction', 'tone.midtone_fraction', 'tone.highlight_fraction',
    'tone.deep_shadow_fraction', 'tone.clipped_dark_fraction', 'tone.clipped_bright_fraction',
    'tone.dynamic_range', 'tone.shadow_span', 'tone.highlight_span', 'tone.tonal_entropy_bits',
    'clarity.detail_energy_fine', 'clarity.detail_energy_coarse', 'clarity.detail_energy_shadow',
    'clarity.detail_energy_midtone', 'clarity.detail_energy_highlight',
    'clarity.detail_share_shadow', 'clarity.detail_share_midtone', 'clarity.detail_share_highlight',
    'clarity.center_detail_energy', 'clarity.periphery_detail_energy',
    'clarity.center_periphery_detail_ratio', 'clarity.mask_coverage',
    'clarity.mask_detail_energy', 'clarity.nonmask_detail_energy', 'clarity.mask_detail_ratio',
    'color.mean_chroma', 'color.chroma_std', 'color.chroma_p95', 'color.colored_fraction',
    'color.monochrome', 'color.warm_area_fraction', 'color.cool_area_fraction',
    'color.neutral_area_fraction', 'color.other_hue_area_fraction',
    'color.warm_cool_area_ratio', 'color.warm_cool_balance',
    'color.warm_highlight_fraction', 'color.cool_highlight_fraction',
    'color.warm_shadow_fraction', 'color.cool_shadow_fraction',
    'color.hue_entropy_bits', 'color.hue_entropy_normalized', 'color.dominant_hue_degrees',
  ];

  const METRIC_GROUPS = [
    { prefix: 'tone.', title: '影调 · tone' },
    { prefix: 'clarity.', title: '清晰度 · clarity' },
    { prefix: 'color.', title: '色彩 · color' },
  ];

  const KEY_METRICS = [
    'tone.luminance_p05',
    'tone.deep_shadow_fraction',
    'tone.luminance_p95',
    'tone.shadow_span',
    'tone.highlight_span',
    'tone.clipped_dark_fraction',
    'tone.clipped_bright_fraction',
    'color.mean_chroma',
    'color.warm_area_fraction',
    'color.cool_area_fraction',
    'color.warm_cool_balance',
    'color.monochrome',
    'clarity.detail_energy_fine',
    'clarity.center_periphery_detail_ratio',
    'clarity.detail_share_shadow',
    'clarity.detail_share_highlight',
  ];

  // ------------------------------------------------------------------
  // 状态
  // ------------------------------------------------------------------

  const state = {
    token: '',
    meta: null,
    metaStatus: 'loading', // loading | ready | error
    metaError: '',
    metaSeq: 0,

    looks: [],
    preferenceFields: FALLBACK_PREFERENCE_FIELDS.slice(),
    preferenceLimit: FALLBACK_PREFERENCE_LIMIT,
    strengthRange: FALLBACK_STRENGTH_RANGE.slice(),
    substyles: [],
    references: [],
    notes: [],
    limits: Object.assign({}, FALLBACK_LIMITS),
    features: {},
    exportFormats: ['jpeg', 'png'],
    prefControls: new Map(),

    // 会话 / 原图
    sessionId: null,
    filename: '',
    sourcePreview: '',
    sourceProfile: null,
    sourceWidth: 0,
    sourceHeight: 0,
    uploading: false,
    uploadSeq: 0,
    uploadAbort: null,
    uploadName: '',

    // 渲染结果
    preview: '',
    previewWidth: 0,
    previewHeight: 0,
    width: 0,
    height: 0,
    nodes: [],
    autoPlan: null,
    resultProfile: null,
    warnings: [],
    renderState: 'idle', // idle | rendering | ready | error
    renderSeq: 0,
    renderAbort: null,
    renderTimer: 0,
    renderInFlight: false,
    renderPending: false,
    renderDirty: false,
    renderPendingAfterUpload: false,
    renderPendingAfterExport: false,
    configRevision: 0,

    // 导出
    exporting: false,
    exportSeq: 0,
    exportAbort: null,
    exportFormat: '',
    exportQuality: FALLBACK_LIMITS.export_jpeg_quality,
    lastExport: null,

    // 视图 / 错误
    compareMode: 'result', // result | source | split
    holdSource: false,
    error: { source: '', message: '' },

    // 当前配置（默认值见契约 §4）
    config: {
      look: '',
      strength: STRENGTH_DEFAULT,
      preference: {},
      autoMask: false,
      clarity: { enabled: false, strength: 0.3, radius: 0.02 },
      splitTone: {
        enabled: false,
        strength: 0.45,
        shadow_hue: 220,
        shadow_tint: 0.35,
        highlight_hue: 45,
        highlight_tint: 0.35,
        balance: 0,
      },
    },
  };

  const dom = {};
  let dragDepth = 0;

  // ------------------------------------------------------------------
  // 基础工具
  // ------------------------------------------------------------------

  class ApiError extends Error {
    constructor(message, status, code) {
      super(message);
      this.name = 'ApiError';
      this.status = Number.isFinite(status) ? status : 0;
      this.code = code || '';
    }
  }

  function byId(id) {
    return document.getElementById(id);
  }

  function createEl(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function safeText(value) {
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    return '';
  }

  function isPlainObject(value) {
    return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
  }

  function toFiniteNumber(value, fallback) {
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    if (typeof value === 'string' && value.trim() !== '') {
      const parsed = Number(value);
      if (Number.isFinite(parsed)) return parsed;
    }
    return fallback;
  }

  function toPositiveInt(value, fallback) {
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || parsed <= 0) return fallback;
    return Math.round(parsed);
  }

  function clamp(value, minimum, maximum) {
    return Math.min(maximum, Math.max(minimum, value));
  }

  function formatBytes(bytes) {
    const value = toFiniteNumber(bytes, 0);
    if (value <= 0) return '0 MB';
    const mib = value / (1024 * 1024);
    if (mib >= 10) return `${Math.round(mib)} MB`;
    if (mib >= 1) return `${mib.toFixed(1)} MB`;
    const kib = value / 1024;
    if (kib >= 1) return `${Math.round(kib)} KB`;
    return `${Math.round(value)} B`;
  }

  function formatSigned(value, digits) {
    const number = toFiniteNumber(value, 0);
    const text = Math.abs(number).toFixed(digits);
    if (Number(text) === 0) return (0).toFixed(digits);
    return `${number > 0 ? '+' : '-'}${text}`;
  }

  function formatLabel(format) {
    return format === 'png' ? 'PNG' : 'JPEG';
  }

  function getExtension(filename) {
    const base = safeText(filename).replace(/^.*[\\/]/, '').trim();
    const dot = base.lastIndexOf('.');
    if (dot <= 0 || dot === base.length - 1) return '';
    return base.slice(dot + 1).toLowerCase();
  }

  function isImageDataUrl(value) {
    if (typeof value !== 'string') return false;
    return IMAGE_DATA_PREFIXES.some((prefix) => value.startsWith(prefix) && value.length > prefix.length + 16);
  }

  function isAbortError(error) {
    return Boolean(error && (error.name === 'AbortError' || error.code === 20));
  }

  function readToken() {
    const meta = document.querySelector('meta[name="studio-token"]');
    return meta ? (meta.getAttribute('content') || '').trim() : '';
  }

  function isPlaceholderToken(token) {
    return !token || token === TOKEN_PLACEHOLDER;
  }

  // ------------------------------------------------------------------
  // 错误与状态提示
  // ------------------------------------------------------------------

  function showError(source, message) {
    if (!dom.errorBanner) return;
    const text = safeText(message).trim() || '发生未知错误，请重试。';
    state.error = { source: source || 'general', message: text };
    syncError();
  }

  function clearError(source) {
    if (!state.error.message) return;
    if (source && state.error.source !== source) return;
    state.error = { source: '', message: '' };
    syncError();
  }

  function syncError() {
    if (!dom.errorBanner) return;
    const hasError = Boolean(state.error.message);
    dom.errorBanner.hidden = !hasError;
    dom.errorTitle.textContent = hasError ? (ERROR_TITLES[state.error.source] || ERROR_TITLES.general) : '';
    dom.errorText.textContent = hasError ? state.error.message : '';
    if (hasError) {
      dom.errorBanner.dataset.source = state.error.source || 'general';
    } else {
      delete dom.errorBanner.dataset.source;
    }
  }

  function setUploadStatus(text, kind) {
    dom.uploadStatus.textContent = safeText(text);
    dom.uploadStatus.dataset.kind = kind || 'idle';
  }

  function setExportStatus(text, kind) {
    dom.exportStatus.textContent = safeText(text);
    dom.exportStatus.dataset.kind = kind || 'idle';
  }

  // ------------------------------------------------------------------
  // HTTP 辅助
  // ------------------------------------------------------------------

  function defaultHttpMessage(status) {
    if (status === 400) return '请求无效（HTTP 400）：请检查文件或参数后重试。';
    if (status === 401) return '会话令牌无效或缺失（HTTP 401）。请刷新页面，或通过本地服务重新打开调色台。';
    if (status === 403) return '内容守卫拒绝了本次操作（HTTP 403）。';
    if (status === 404) return '请求的资源不存在（HTTP 404）。';
    if (status === 405) return '不支持的请求方法（HTTP 405）。';
    if (status === 411) return '请求缺少长度信息（HTTP 411）。';
    if (status === 413) return '请求内容过大（HTTP 413）。';
    if (status === 429) return '本地服务正忙（HTTP 429），请稍后重试。';
    if (status === 503) return '服务暂时不可用（HTTP 503）。';
    if (status >= 500) return `本地服务内部错误（HTTP ${status}）。`;
    return `请求失败（HTTP ${status}）。`;
  }

  async function readErrorResponse(response) {
    let message = '';
    let code = '';
    try {
      const contentType = (response.headers.get('content-type') || '').toLowerCase();
      if (contentType.includes('json')) {
        const data = await response.json();
        if (isPlainObject(data)) {
          if (isPlainObject(data.error)) {
            if (typeof data.error.message === 'string' && data.error.message.trim()) {
              message = data.error.message.trim();
            }
            if (typeof data.error.code === 'string') code = data.error.code;
          } else if (typeof data.error === 'string' && data.error.trim()) {
            message = data.error.trim();
          } else if (typeof data.message === 'string' && data.message.trim()) {
            message = data.message.trim();
          }
        }
      }
    } catch (_) {
      // 错误响应无法解析时回退到通用提示。
    }
    if (!message) message = defaultHttpMessage(response.status);
    return new ApiError(message, response.status, code);
  }

  async function requestJson(url, options) {
    const opts = options || {};
    const method = opts.method || 'GET';
    const headers = Object.assign(
      { 'X-Studio-Token': state.token, Accept: 'application/json' },
      opts.headers || {}
    );
    let response;
    try {
      response = await fetch(url, {
        method,
        headers,
        body: opts.body,
        signal: opts.signal,
        cache: 'no-store',
      });
    } catch (error) {
      if (isAbortError(error)) throw error;
      throw new ApiError('无法连接本地服务。请确认调色台仍在运行，然后刷新页面重试。', 0, 'network');
    }
    if (!response.ok) throw await readErrorResponse(response);
    let data;
    try {
      data = await response.json();
    } catch (_) {
      throw new ApiError('服务端返回了无法解析的响应。', response.status, 'bad-json');
    }
    if (!isPlainObject(data)) {
      throw new ApiError('服务端返回了意外的响应格式。', response.status, 'bad-shape');
    }
    if (data.ok === false) {
      const message = isPlainObject(data.error) && typeof data.error.message === 'string' && data.error.message.trim()
        ? data.error.message.trim()
        : '请求未成功。';
      const code = isPlainObject(data.error) && typeof data.error.code === 'string' ? data.error.code : '';
      throw new ApiError(message, response.status, code);
    }
    return data;
  }

  function humanizeError(error, fallback) {
    if (error instanceof ApiError) return error.message || fallback;
    if (error && error.name === 'TypeError') {
      return '无法连接本地服务。请确认调色台仍在运行，然后刷新页面重试。';
    }
    if (error && typeof error.message === 'string' && error.message.trim()) return error.message.trim();
    return fallback;
  }

  // ------------------------------------------------------------------
  // 配置默认值 / 边界 / 能力
  // ------------------------------------------------------------------

  function defaultLookName() {
    if (state.looks.some((look) => look.name === 'natural')) return 'natural';
    return state.looks.length ? state.looks[0].name : '';
  }

  function strengthBounds() {
    let min = toFiniteNumber(state.strengthRange[0], FALLBACK_STRENGTH_RANGE[0]);
    let max = toFiniteNumber(state.strengthRange[1], FALLBACK_STRENGTH_RANGE[1]);
    if (!(max > min)) {
      min = FALLBACK_STRENGTH_RANGE[0];
      max = FALLBACK_STRENGTH_RANGE[1];
    }
    return { min, max };
  }

  function defaultQuality() {
    return clamp(Math.round(toFiniteNumber(state.limits.export_jpeg_quality, FALLBACK_LIMITS.export_jpeg_quality)), EXPORT_QUALITY_MIN, EXPORT_QUALITY_MAX);
  }

  function featureEnabled(name) {
    const features = state.features;
    if (isPlainObject(features) && Object.prototype.hasOwnProperty.call(features, name) && features[name] === false) {
      return false;
    }
    return true;
  }

  function exportFormatAllowed(format) {
    return state.exportFormats.includes(format);
  }

  function resetConfigToDefaults() {
    const bounds = strengthBounds();
    const preference = {};
    for (const field of state.preferenceFields) preference[field] = 0;
    state.config = {
      look: defaultLookName(),
      strength: clamp(STRENGTH_DEFAULT, bounds.min, bounds.max),
      preference,
      autoMask: false,
      clarity: {
        enabled: CLARITY_DEFAULT.enabled,
        strength: CLARITY_DEFAULT.strength,
        radius: CLARITY_DEFAULT.radius,
      },
      splitTone: {
        enabled: SPLIT_TONE_DEFAULT.enabled,
        strength: SPLIT_TONE_DEFAULT.strength,
        shadow_hue: SPLIT_TONE_DEFAULT.shadow_hue,
        shadow_tint: SPLIT_TONE_DEFAULT.shadow_tint,
        highlight_hue: SPLIT_TONE_DEFAULT.highlight_hue,
        highlight_tint: SPLIT_TONE_DEFAULT.highlight_tint,
        balance: SPLIT_TONE_DEFAULT.balance,
      },
    };
  }

  function buildConfigPayload() {
    const bounds = strengthBounds();
    const autoMask = Boolean(state.config.autoMask) && featureEnabled('auto_mask');
    const preference = {};
    for (const field of state.preferenceFields) {
      preference[field] = autoMask
        ? 0
        : clamp(toFiniteNumber(state.config.preference[field], 0), -state.preferenceLimit, state.preferenceLimit);
    }
    const payload = {
      session_id: state.sessionId,
      look: autoMask ? null : (state.config.look || null),
      strength: autoMask ? 1.0 : clamp(toFiniteNumber(state.config.strength, STRENGTH_DEFAULT), bounds.min, bounds.max),
      preference,
      auto_mask: autoMask,
      clarity: null,
      split_tone: null,
    };

    if (state.config.clarity.enabled && featureEnabled('clarity')) {
      payload.clarity = {
        strength: clamp(toFiniteNumber(state.config.clarity.strength, CLARITY_DEFAULT.strength), CLARITY_BOUNDS.strength[0], CLARITY_BOUNDS.strength[1]),
        radius: clamp(toFiniteNumber(state.config.clarity.radius, CLARITY_DEFAULT.radius), CLARITY_BOUNDS.radius[0], CLARITY_BOUNDS.radius[1]),
      };
    }

    if (state.config.splitTone.enabled && featureEnabled('split_tone')) {
      const split = state.config.splitTone;
      const out = {};
      for (const key of SPLIT_KEYS) {
        const range = SPLIT_BOUNDS[key];
        out[key] = clamp(toFiniteNumber(split[key], SPLIT_TONE_DEFAULT[key]), range[0], range[1]);
      }
      payload.split_tone = out;
    }

    return payload;
  }

  function buildRenderPayload() {
    return Object.assign(buildConfigPayload(), { include_profile: true });
  }

  function buildExportPayload(format) {
    const payload = buildConfigPayload();
    payload.format = format === 'png' ? 'png' : 'jpeg';
    if (payload.format === 'jpeg') payload.quality = clamp(Math.round(state.exportQuality), EXPORT_QUALITY_MIN, EXPORT_QUALITY_MAX);
    return payload;
  }

  // ------------------------------------------------------------------
  // 缓存 DOM
  // ------------------------------------------------------------------

  function cacheDom() {
    dom.versionChip = byId('version-chip');
    dom.sessionChip = byId('session-chip');
    dom.chooseButtons = Array.from(document.querySelectorAll('[data-action="choose"]'));
    dom.renderBtn = byId('render-btn');
    dom.resetBtn = byId('reset-btn');
    dom.exportButtons = Array.from(document.querySelectorAll('[data-export-format]'));

    dom.errorBanner = byId('error-banner');
    dom.errorTitle = byId('error-title');
    dom.errorText = byId('error-text');
    dom.errorDismissBtn = byId('error-dismiss-btn');

    dom.dropzone = byId('dropzone');
    dom.fileInput = byId('file-input');
    dom.uploadLimits = byId('upload-limits');
    dom.fileCard = byId('file-card');
    dom.fileName = byId('file-name');
    dom.fileMeta = byId('file-meta');
    dom.fileState = byId('file-state');
    dom.uploadStatus = byId('upload-status');
    dom.metaRetryRow = byId('meta-retry-row');
    dom.metaRetryBtn = byId('meta-retry-btn');

    dom.baseFields = byId('base-fields');
    dom.lookSelect = byId('look-select');
    dom.lookDescription = byId('look-description');
    dom.strength = byId('strength');
    dom.strengthValue = byId('strength-value');
    dom.preferenceList = byId('preference-list');
    dom.autoMaskLockNote = byId('auto-mask-lock-note');

    dom.autoMask = byId('auto-mask');
    dom.autoMaskNote = byId('auto-mask-note');
    dom.autoMaskUnavailable = byId('auto-mask-unavailable');

    dom.clarityEnabled = byId('clarity-enabled');
    dom.clarityControls = byId('clarity-controls');
    dom.clarityStrength = byId('clarity-strength');
    dom.clarityStrengthValue = byId('clarity-strength-value');
    dom.clarityRadius = byId('clarity-radius');
    dom.clarityRadiusValue = byId('clarity-radius-value');
    dom.clarityUnavailable = byId('clarity-unavailable');

    dom.splitEnabled = byId('split-enabled');
    dom.splitControls = byId('split-controls');
    dom.splitInputs = Array.from(dom.splitControls.querySelectorAll('input[type="range"]'));
    dom.splitStrength = byId('split-strength');
    dom.splitStrengthValue = byId('split-strength-value');
    dom.splitShadowHue = byId('split-shadow-hue');
    dom.splitShadowHueValue = byId('split-shadow-hue-value');
    dom.splitShadowTint = byId('split-shadow-tint');
    dom.splitShadowTintValue = byId('split-shadow-tint-value');
    dom.splitHighlightHue = byId('split-highlight-hue');
    dom.splitHighlightHueValue = byId('split-highlight-hue-value');
    dom.splitHighlightTint = byId('split-highlight-tint');
    dom.splitHighlightTintValue = byId('split-highlight-tint-value');
    dom.splitBalance = byId('split-balance');
    dom.splitBalanceValue = byId('split-balance-value');
    dom.splitUnavailable = byId('split-unavailable');

    dom.reviewTitle = byId('review-title');
    dom.renderStatus = byId('render-status');
    dom.compareButtons = Array.from(document.querySelectorAll('[data-compare]'));
    dom.holdSourceBtn = byId('hold-source-btn');
    dom.compareStage = byId('compare-stage');
    dom.compareEmpty = byId('compare-empty');
    dom.paneSource = byId('pane-source');
    dom.paneResult = byId('pane-result');
    dom.sourceImage = byId('source-image');
    dom.resultImage = byId('result-image');
    dom.stageLoading = byId('stage-loading');
    dom.stageLoadingText = byId('stage-loading-text');
    dom.stageBadge = byId('stage-badge');
    dom.sourceDim = byId('source-dim');
    dom.resultDim = byId('result-dim');
    dom.previewDim = byId('preview-dim');
    dom.compareState = byId('compare-state');

    dom.warningsCard = byId('warnings-card');
    dom.warningsCount = byId('warnings-count');
    dom.warningsList = byId('warnings-list');
    dom.warningsEmpty = byId('warnings-empty');

    dom.nodesCount = byId('nodes-count');
    dom.nodesList = byId('nodes-list');
    dom.nodesEmpty = byId('nodes-empty');

    dom.planBadge = byId('plan-badge');
    dom.planContent = byId('plan-content');
    dom.planEmpty = byId('plan-empty');

    dom.metricsEmpty = byId('metrics-empty');
    dom.metricsBody = byId('metrics-body');
    dom.metricsPending = byId('metrics-pending');
    dom.keyMetricsBody = byId('key-metrics-body');
    dom.allMetricsBody = byId('all-metrics-body');
    dom.allMetricsCount = byId('all-metrics-count');

    dom.exportQualityRow = byId('export-quality-row');
    dom.exportQuality = byId('export-quality');
    dom.exportQualityValue = byId('export-quality-value');
    dom.exportStatus = byId('export-status');
    dom.downloadRow = byId('download-row');
    dom.downloadInfo = byId('download-info');
    dom.downloadLink = byId('download-link');
    dom.exportHint = byId('export-hint');
    dom.exportUnavailable = byId('export-unavailable');

    dom.substyleList = byId('substyle-list');
    dom.referenceList = byId('reference-list');
    dom.metaNotes = byId('meta-notes');
  }

  // ------------------------------------------------------------------
  // 控件同步（值 + 禁用状态）
  // ------------------------------------------------------------------

  function syncLookDescription() {
    const container = dom.lookDescription;
    if (!container) return;
    container.replaceChildren();
    if (!state.looks.length) {
      container.textContent = state.metaStatus === 'loading' ? '正在加载预设说明…' : '—';
      return;
    }
    const look = state.looks.find((item) => item.name === state.config.look);
    if (!look) {
      container.textContent = '—';
      return;
    }
    const title = createEl('strong', '', look.display_name || look.name);
    const code = createEl('code', '', look.name);
    const desc = createEl('span', '', look.description || '（该预设暂无说明）');
    container.append(title, document.createTextNode(' · '), code, document.createTextNode(' — '), desc);
  }

  function syncControls() {
    const metaReady = state.metaStatus === 'ready';
    const hasSession = Boolean(state.sessionId);
    const hasSource = Boolean(state.sourcePreview);
    const exporting = state.exporting;
    const rendering = state.renderState === 'rendering';

    // 值
    if (!state.looks.some((look) => look.name === state.config.look)) {
      state.config.look = defaultLookName();
    }
    dom.lookSelect.value = state.config.look || '';
    syncLookDescription();

    const bounds = strengthBounds();
    dom.strength.min = String(bounds.min);
    dom.strength.max = String(bounds.max);
    dom.strength.step = '0.05';
    dom.strength.value = String(state.config.strength);
    dom.strengthValue.textContent = state.config.strength.toFixed(2);

    for (const [field, control] of state.prefControls) {
      const value = clamp(toFiniteNumber(state.config.preference[field], 0), -state.preferenceLimit, state.preferenceLimit);
      control.input.min = String(-state.preferenceLimit);
      control.input.max = String(state.preferenceLimit);
      control.input.value = String(value);
      control.output.textContent = formatSigned(value, 2);
    }

    dom.autoMask.checked = Boolean(state.config.autoMask);
    dom.clarityEnabled.checked = Boolean(state.config.clarity.enabled);
    dom.clarityStrength.value = String(state.config.clarity.strength);
    dom.clarityStrengthValue.textContent = state.config.clarity.strength.toFixed(2);
    dom.clarityRadius.value = String(state.config.clarity.radius);
    dom.clarityRadiusValue.textContent = state.config.clarity.radius.toFixed(3);

    dom.splitEnabled.checked = Boolean(state.config.splitTone.enabled);
    dom.splitStrength.value = String(state.config.splitTone.strength);
    dom.splitStrengthValue.textContent = state.config.splitTone.strength.toFixed(2);
    dom.splitShadowHue.value = String(state.config.splitTone.shadow_hue);
    dom.splitShadowHueValue.textContent = `${Math.round(state.config.splitTone.shadow_hue)}°`;
    dom.splitShadowTint.value = String(state.config.splitTone.shadow_tint);
    dom.splitShadowTintValue.textContent = state.config.splitTone.shadow_tint.toFixed(2);
    dom.splitHighlightHue.value = String(state.config.splitTone.highlight_hue);
    dom.splitHighlightHueValue.textContent = `${Math.round(state.config.splitTone.highlight_hue)}°`;
    dom.splitHighlightTint.value = String(state.config.splitTone.highlight_tint);
    dom.splitHighlightTintValue.textContent = state.config.splitTone.highlight_tint.toFixed(2);
    dom.splitBalance.value = String(state.config.splitTone.balance);
    dom.splitBalanceValue.textContent = formatSigned(state.config.splitTone.balance, 2);

    dom.exportQuality.value = String(state.exportQuality);
    dom.exportQualityValue.textContent = String(state.exportQuality);

    // 能力 / 禁用
    const autoAvailable = featureEnabled('auto_mask');
    const clarityAvailable = featureEnabled('clarity');
    const splitAvailable = featureEnabled('split_tone');
    const autoLocked = Boolean(state.config.autoMask) && autoAvailable;
    const lockBase = !metaReady || autoLocked || exporting;
    const lockClarity = !metaReady || !clarityAvailable || !state.config.clarity.enabled || exporting;
    const lockSplit = !metaReady || !splitAvailable || !state.config.splitTone.enabled || exporting;

    // fieldset 与原子的 disabled 同时设置：既保证原生禁用，也让可访问性树 / 自动化检查一致。
    dom.baseFields.disabled = lockBase;
    dom.lookSelect.disabled = lockBase;
    dom.strength.disabled = lockBase;
    for (const control of state.prefControls.values()) control.input.disabled = lockBase;
    dom.autoMaskLockNote.hidden = !autoLocked;
    dom.autoMask.disabled = !metaReady || !autoAvailable || exporting;
    dom.autoMaskUnavailable.hidden = autoAvailable;
    dom.clarityEnabled.disabled = !metaReady || !clarityAvailable || exporting;
    dom.clarityControls.disabled = lockClarity;
    dom.clarityStrength.disabled = lockClarity;
    dom.clarityRadius.disabled = lockClarity;
    dom.clarityUnavailable.hidden = clarityAvailable;
    dom.splitEnabled.disabled = !metaReady || !splitAvailable || exporting;
    dom.splitControls.disabled = lockSplit;
    for (const input of dom.splitInputs) input.disabled = lockSplit;
    dom.splitUnavailable.hidden = splitAvailable;

    for (const button of dom.chooseButtons) button.disabled = !metaReady || exporting;
    dom.fileInput.disabled = !metaReady || exporting;
    dom.renderBtn.disabled = !hasSession || state.uploading || rendering || exporting;
    dom.resetBtn.disabled = exporting;
    dom.metaRetryRow.hidden = state.metaStatus !== 'error';
    dom.metaRetryBtn.disabled = state.metaStatus === 'loading';

    for (const button of dom.exportButtons) {
      const format = button.getAttribute('data-export-format');
      // 导出前等待当前预览渲染结束（服务端每会话单飞 + 全局并发上限）；
      // 导出期间暂停所有预览渲染，结束后再按需补渲染。
      button.disabled = !hasSession || state.uploading || exporting || rendering || state.renderInFlight || !exportFormatAllowed(format);
    }
    dom.exportQuality.disabled = exporting || !exportFormatAllowed('jpeg');
    dom.exportQualityRow.hidden = !exportFormatAllowed('jpeg');
    dom.exportUnavailable.hidden = state.exportFormats.length > 0;

    for (const button of dom.compareButtons) button.disabled = !hasSource;
    dom.holdSourceBtn.disabled = !hasSource;

    dom.renderBtn.textContent = rendering ? '渲染中…' : '渲染';
    dom.renderBtn.setAttribute('aria-busy', rendering ? 'true' : 'false');
  }

  // ------------------------------------------------------------------
  // 预览 / 对比视图
  // ------------------------------------------------------------------

  function evaluateCompareView() {
    const hasSource = Boolean(state.sourcePreview);
    const hasResult = Boolean(state.preview);
    const holding = state.holdSource && hasSource;
    let view = 'empty';
    if (hasSource) {
      if (holding || state.compareMode === 'source') view = 'source';
      else if (state.compareMode === 'split') view = hasResult ? 'split' : 'source';
      else view = hasResult ? 'result' : 'source';
    }
    return { hasSource, hasResult, holding, view };
  }

  function syncCompare() {
    const info = evaluateCompareView();
    const { hasSource, hasResult, holding, view } = info;
    const busy = state.uploading || state.renderState === 'rendering';

    dom.compareStage.dataset.mode = view;
    dom.compareStage.dataset.holding = holding ? 'true' : 'false';
    dom.compareStage.setAttribute('aria-busy', busy ? 'true' : 'false');
    dom.compareEmpty.hidden = view !== 'empty';
    dom.paneSource.hidden = view === 'empty' || view === 'result';
    dom.paneResult.hidden = view !== 'result' && view !== 'split';

    // loading 遮罩
    let overlayText = '';
    if (state.uploading) {
      overlayText = state.uploadName ? `正在上传「${state.uploadName}」…` : '正在上传并分析原图…';
    } else if (state.renderState === 'rendering') {
      overlayText = '正在渲染调色结果…';
    }
    dom.stageLoading.hidden = !overlayText;
    if (overlayText) dom.stageLoadingText.textContent = overlayText;

    // 阶段角标
    let badge = '';
    if (hasSource) {
      if (holding) badge = '原图（按住）';
      else if (state.uploading || state.renderState === 'rendering') badge = '';
      else if (!hasResult) {
        if (state.renderState === 'error') badge = '渲染失败 · 显示原图';
        else if (state.exporting) badge = '导出中 · 等待渲染';
        else badge = '尚未渲染';
      } else if (state.renderState === 'error') badge = '上次结果 · 渲染失败';
      else if (state.renderDirty) badge = state.exporting ? '导出中 · 结果待更新' : '结果待更新';
    }
    dom.stageBadge.hidden = !badge;
    dom.stageBadge.textContent = badge;

    // 对比按钮状态
    for (const button of dom.compareButtons) {
      const mode = button.getAttribute('data-compare');
      button.setAttribute('aria-pressed', mode === state.compareMode ? 'true' : 'false');
    }
    dom.holdSourceBtn.setAttribute('aria-pressed', holding ? 'true' : 'false');

    // 尺寸与当前视图
    dom.sourceDim.textContent = hasSource
      ? `原图 ${state.sourceWidth || '—'} × ${state.sourceHeight || '—'}`
      : '原图：—';
    dom.resultDim.textContent = hasResult
      ? `结果 ${state.width || '—'} × ${state.height || '—'}`
      : '结果：—';
    dom.previewDim.textContent = hasResult && state.previewWidth
      ? `预览 ${state.previewWidth} × ${state.previewHeight || '—'}`
      : '预览：—';

    let stateText = '当前显示：尚未载入照片';
    if (view === 'result') stateText = '当前显示：调色结果';
    else if (view === 'split') stateText = '当前显示：并排（左原图 / 右结果）';
    else if (view === 'source') {
      if (holding) stateText = '当前显示：原图（按住对比）';
      else if (state.compareMode === 'result' && !hasResult) stateText = '当前显示：原图（等待结果）';
      else stateText = '当前显示：原图';
    }
    dom.compareState.textContent = stateText;
  }

  // ------------------------------------------------------------------
  // 状态栏 / 顶部条
  // ------------------------------------------------------------------

  function syncStatus() {
    const hasSession = Boolean(state.sessionId);
    const rendering = state.renderState === 'rendering';
    let text = '';
    let kind = 'idle';

    if (state.metaStatus === 'loading') {
      text = '正在加载工作台配置…';
      kind = 'busy';
    } else if (state.metaStatus === 'error') {
      text = '配置加载失败，请重试加载或刷新页面。';
      kind = 'error';
    } else if (state.uploading) {
      text = state.uploadName ? `正在上传并分析「${state.uploadName}」…` : '正在上传并分析照片…';
      kind = 'busy';
    } else if (state.exporting) {
      text = '正在导出完整分辨率成片（导出期间参数已锁定）…';
      kind = 'busy';
    } else if (!hasSession) {
      text = '尚未载入照片。拖入或选择一张照片开始。';
      kind = 'idle';
    } else if (rendering) {
      text = '正在渲染调色结果…';
      kind = 'busy';
    } else if (state.renderState === 'error') {
      text = state.preview
        ? '渲染失败；当前显示上次成功结果，可点击“渲染”重试。'
        : '渲染失败；请查看错误提示后点击“渲染”重试。';
      kind = 'error';
    } else if (state.renderState === 'ready') {
      if (state.renderDirty) {
        text = state.renderTimer ? '参数已更改，正在等待自动渲染…' : '参数已更改，等待渲染…';
        kind = 'warn';
      } else {
        text = `渲染完成 · ${state.nodes.length} 个节点 · 当前配置已生效`;
        kind = 'ok';
      }
    } else if (state.renderDirty) {
      text = '原图已载入，即将渲染…';
      kind = 'busy';
    } else {
      text = '原图已载入，准备渲染…';
      kind = 'idle';
    }
    dom.renderStatus.textContent = text;
    dom.renderStatus.dataset.kind = kind;

    let chipText = '未载入照片';
    let chipState = 'empty';
    if (state.metaStatus === 'loading') {
      chipText = '正在启动…';
      chipState = 'busy';
    } else if (state.metaStatus === 'error') {
      chipText = '配置未加载';
      chipState = 'error';
    } else if (state.uploading) {
      chipText = '正在上传…';
      chipState = 'busy';
    } else if (state.exporting) {
      chipText = '正在导出…';
      chipState = 'busy';
    } else if (hasSession && rendering) {
      chipText = '渲染中…';
      chipState = 'busy';
    } else if (hasSession && state.renderState === 'error') {
      chipText = state.preview ? '已载入 · 渲染失败' : '渲染失败';
      chipState = 'error';
    } else if (hasSession && state.renderState === 'ready') {
      chipText = state.renderDirty
        ? '已载入 · 待更新'
        : `已载入 · ${state.sourceWidth || '—'}×${state.sourceHeight || '—'}`;
      chipState = state.renderDirty ? 'busy' : 'ready';
    } else if (hasSession) {
      chipText = state.renderDirty
        ? '已载入 · 准备渲染'
        : `已载入 · ${state.sourceWidth || '—'}×${state.sourceHeight || '—'}`;
      chipState = state.renderDirty ? 'busy' : 'ready';
    }
    dom.sessionChip.textContent = chipText;
    dom.sessionChip.dataset.state = chipState;

    let appState = 'idle';
    if (state.metaStatus === 'loading') appState = 'booting';
    else if (state.metaStatus === 'error') appState = 'meta-error';
    else if (state.uploading) appState = 'uploading';
    else if (state.exporting) appState = 'exporting';
    else if (rendering) appState = 'rendering';
    else if (!hasSession) appState = 'idle';
    else if (state.renderState === 'error') appState = 'render-error';
    else if (state.renderDirty) appState = 'dirty';
    else if (state.renderState === 'ready') appState = 'ready';
    document.body.dataset.appState = appState;
    document.body.dataset.renderState = state.renderState;
    document.body.dataset.hasSession = hasSession ? 'true' : 'false';
  }

  // ------------------------------------------------------------------
  // 结果区：节点 / 自动方案 / 警告 / 风格度量
  // ------------------------------------------------------------------

  function formatParamValue(value) {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'number') {
      if (!Number.isFinite(value)) return String(value);
      return String(Number(value.toFixed(3)));
    }
    if (typeof value === 'boolean') return value ? '是' : '否';
    if (typeof value === 'string') {
      return value.length > 200 ? `${value.slice(0, 200)}…` : value;
    }
    try {
      const text = JSON.stringify(value);
      if (typeof text !== 'string') return String(value);
      return text.length > 200 ? `${text.slice(0, 200)}…` : text;
    } catch (_) {
      return String(value);
    }
  }

  function buildNodeCard(node, position) {
    const info = isPlainObject(node) ? node : {};
    const card = createEl('article', 'node-card');
    const head = createEl('div', 'node-card__head');

    const indexValue = toFiniteNumber(info.index, position);
    head.append(createEl('span', 'node-card__index', `#${Number.isFinite(indexValue) ? indexValue : position}`));

    const name = safeText(info.display_name).trim() || safeText(info.type).trim() || '未命名节点';
    head.append(createEl('h3', 'node-card__name', name));

    const enabled = info.enabled !== false;
    head.append(createEl('span', `badge ${enabled ? 'badge--ok' : 'badge--off'}`, enabled ? '启用' : '停用'));

    const hasMask = Boolean(info.has_mask);
    head.append(createEl('span', `badge ${hasMask ? 'badge--accent' : 'badge--muted'}`, hasMask ? '局部蒙版' : '全局'));

    const typeName = safeText(info.type).trim();
    if (typeName) head.append(createEl('code', 'node-card__type', typeName));
    card.append(head);

    const params = isPlainObject(info.params) ? info.params : null;
    if (params && Object.keys(params).length) {
      const list = createEl('dl', 'param-list');
      for (const key of Object.keys(params)) {
        const item = createEl('div', 'param-list__item');
        item.append(createEl('dt', '', key));
        item.append(createEl('dd', '', formatParamValue(params[key])));
        list.append(item);
      }
      card.append(list);
    } else {
      card.append(createEl('p', 'node-card__noparams', '无参数摘要'));
    }
    return card;
  }

  function renderNodes() {
    const nodes = Array.isArray(state.nodes) ? state.nodes : [];
    const hasResult = Boolean(state.preview);
    dom.nodesCount.textContent = hasResult ? `${nodes.length} 个节点` : '—';
    dom.nodesList.replaceChildren();

    if (!hasResult) {
      dom.nodesList.hidden = true;
      dom.nodesEmpty.hidden = false;
      dom.nodesEmpty.textContent = state.renderState === 'error'
        ? '渲染失败；成功渲染后显示处理节点（顺序：基底 → 清晰度 → 冷暖分离）。'
        : '渲染后显示处理节点（顺序：基底 → 清晰度 → 冷暖分离）。';
      return;
    }
    if (!nodes.length) {
      dom.nodesList.hidden = true;
      dom.nodesEmpty.hidden = false;
      dom.nodesEmpty.textContent = '本次渲染没有处理节点（可能强度为 0，或自动方案没有可应用的步骤）。';
      return;
    }
    dom.nodesEmpty.hidden = true;
    dom.nodesList.hidden = false;
    nodes.forEach((node, position) => dom.nodesList.append(buildNodeCard(node, position)));
  }

  function renderPlan() {
    const plan = isPlainObject(state.autoPlan) ? state.autoPlan : null;
    const hasResult = Boolean(state.preview);
    const configAuto = Boolean(state.config.autoMask) && featureEnabled('auto_mask');
    dom.planContent.replaceChildren();
    dom.planBadge.hidden = true;

    if (plan) {
      const applied = plan.applied !== false;
      dom.planBadge.hidden = false;
      dom.planBadge.textContent = applied ? '已应用' : '未应用';
      dom.planBadge.className = `badge ${applied ? 'badge--accent' : 'badge--muted'}`;

      const nodeCount = Number.isInteger(plan.node_count) && plan.node_count >= 0 ? plan.node_count : null;
      const skippedCount = Number.isInteger(plan.skipped_count) && plan.skipped_count >= 0 ? plan.skipped_count : null;
      const parts = [];
      if (nodeCount !== null) parts.push(`节点 ${nodeCount} 个`);
      if (skippedCount !== null) parts.push(`跳过 ${skippedCount} 项`);
      if (parts.length) dom.planContent.append(createEl('p', 'plan-summary', parts.join(' · ')));

      const lines = Array.isArray(plan.lines) ? plan.lines.filter((line) => typeof line === 'string') : [];
      if (lines.length) {
        const pre = createEl('pre', 'plan-lines', lines.join('\n'));
        pre.setAttribute('aria-label', '自动蒙版方案文字摘要');
        dom.planContent.append(pre);
      } else {
        dom.planContent.append(createEl('p', 'plan-summary', '本次渲染未提供方案文字摘要。'));
      }

      if (!configAuto && state.renderDirty) {
        dom.planContent.append(createEl('p', 'inline-note', '当前配置已关闭自动蒙版；以上为上次渲染的方案，结果待更新。'));
      }
      dom.planContent.hidden = false;
      dom.planEmpty.hidden = true;
      return;
    }

    dom.planContent.hidden = true;
    dom.planEmpty.hidden = false;
    if (configAuto) {
      if (hasResult) dom.planEmpty.textContent = '当前结果尚未包含自动蒙版方案；等待重新渲染。';
      else if (state.renderState === 'error') dom.planEmpty.textContent = '已启用自动蒙版；渲染成功后显示方案摘要。';
      else dom.planEmpty.textContent = '已启用自动蒙版；渲染完成后显示方案摘要。';
    } else {
      dom.planEmpty.textContent = '未启用自动蒙版（使用预设基底）。';
    }
  }

  function renderWarnings() {
    const warnings = Array.isArray(state.warnings)
      ? state.warnings.filter((item) => typeof item === 'string' && item.trim())
      : [];
    const hasResult = Boolean(state.preview);
    dom.warningsList.replaceChildren();
    dom.warningsCard.classList.toggle('has-warnings', warnings.length > 0);

    if (!hasResult) {
      dom.warningsList.hidden = true;
      dom.warningsEmpty.hidden = false;
      dom.warningsCount.textContent = '—';
      dom.warningsEmpty.textContent = state.renderState === 'error'
        ? '渲染失败；成功渲染后显示警告信息。'
        : '渲染后显示警告信息。';
      return;
    }
    if (!warnings.length) {
      dom.warningsList.hidden = true;
      dom.warningsEmpty.hidden = false;
      dom.warningsCount.textContent = '0 条';
      dom.warningsEmpty.textContent = '本次渲染没有警告。';
      return;
    }
    dom.warningsEmpty.hidden = true;
    dom.warningsList.hidden = false;
    dom.warningsCount.textContent = `${warnings.length} 条`;
    for (const warning of warnings) dom.warningsList.append(createEl('li', '', warning));
  }

  // ---- 风格度量 ----

  function isPercentMetric(name) {
    return name.endsWith('_fraction') || name === 'clarity.mask_coverage' || name.startsWith('clarity.detail_share_');
  }

  function metricPrecision(name) {
    if (name === 'color.dominant_hue_degrees') return 0;
    if (name === 'tone.tonal_entropy_bits' || name === 'color.hue_entropy_bits') return 2;
    if (name === 'color.hue_entropy_normalized') return 3;
    if (name === 'color.warm_cool_balance') return 3;
    if (name === 'clarity.center_periphery_detail_ratio' || name === 'clarity.mask_detail_ratio' || name === 'color.warm_cool_area_ratio') return 2;
    if (name.startsWith('clarity.')) return 4;
    if (name.startsWith('color.') && name.includes('chroma')) return 4;
    return 3;
  }

  function metricUnit(name) {
    if (name === 'color.dominant_hue_degrees') return '°';
    if (name === 'tone.tonal_entropy_bits' || name === 'color.hue_entropy_bits') return ' bit';
    return '';
  }

  function formatMetricValue(name, value) {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'boolean') return value ? '是' : '否';
    if (typeof value !== 'number' || !Number.isFinite(value)) return safeText(value) || '—';
    if (isPercentMetric(name)) return `${(value * 100).toFixed(1)}%`;
    if (name === 'color.dominant_hue_degrees') return `${value.toFixed(0)}°`;
    if (name === 'tone.tonal_entropy_bits' || name === 'color.hue_entropy_bits') return `${value.toFixed(2)} bit`;
    return value.toFixed(metricPrecision(name));
  }

  function formatMetricDelta(name, sourceValue, resultValue) {
    if (typeof sourceValue === 'boolean' && typeof resultValue === 'boolean') {
      if (sourceValue === resultValue) return '同';
      return `${sourceValue ? '是' : '否'} → ${resultValue ? '是' : '否'}`;
    }
    const hasSource = typeof sourceValue === 'number' && Number.isFinite(sourceValue);
    const hasResult = typeof resultValue === 'number' && Number.isFinite(resultValue);
    if (!hasSource || !hasResult) return '—';
    const diff = resultValue - sourceValue;
    if (isPercentMetric(name)) {
      const pp = diff * 100;
      if (Math.abs(pp) < 0.05) return '0.0 pp';
      return `${pp > 0 ? '+' : '-'}${Math.abs(pp).toFixed(1)} pp`;
    }
    const digits = metricPrecision(name);
    const threshold = 0.5 * Math.pow(10, -digits);
    if (Math.abs(diff) < threshold) return `${(0).toFixed(digits)}${metricUnit(name)}`;
    return `${diff > 0 ? '+' : '-'}${Math.abs(diff).toFixed(digits)}${metricUnit(name)}`;
  }

  function rawTitleFor(value) {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    if (typeof value === 'boolean') return value ? 'true' : 'false';
    return safeText(value) || '—';
  }

  function buildMetricRow(name, sourceProfile, resultProfile) {
    const row = document.createElement('tr');
    const th = document.createElement('th');
    th.scope = 'row';
    const labelWrap = createEl('span', 'metric-name');
    labelWrap.append(createEl('span', 'metric-label', METRIC_LABELS[name] || name));
    labelWrap.append(createEl('code', 'metric-key', name));
    th.append(labelWrap);

    const sourceValue = sourceProfile ? sourceProfile[name] : undefined;
    const resultValue = resultProfile ? resultProfile[name] : undefined;

    const sourceCell = createEl('td', 'metric-value', formatMetricValue(name, sourceValue));
    sourceCell.title = `原始值：${rawTitleFor(sourceValue)}`;
    const resultCell = createEl('td', 'metric-value', formatMetricValue(name, resultValue));
    resultCell.title = `原始值：${rawTitleFor(resultValue)}`;
    const deltaCell = createEl('td', 'metric-delta', formatMetricDelta(name, sourceValue, resultValue));

    row.append(th, sourceCell, resultCell, deltaCell);
    return row;
  }

  function buildMetricGroupRow(title) {
    const row = document.createElement('tr');
    row.className = 'metric-group';
    const th = document.createElement('th');
    th.colSpan = 4;
    th.scope = 'colgroup';
    th.textContent = title;
    row.append(th);
    return row;
  }

  function renderMetrics() {
    const source = isPlainObject(state.sourceProfile) ? state.sourceProfile : null;
    const result = isPlainObject(state.resultProfile) ? state.resultProfile : null;
    const hasSource = Boolean(source);

    dom.metricsEmpty.hidden = hasSource;
    dom.metricsBody.hidden = !hasSource;
    if (!hasSource) {
      dom.keyMetricsBody.replaceChildren();
      dom.allMetricsBody.replaceChildren();
      dom.metricsPending.hidden = true;
      return;
    }

    if (!result) {
      dom.metricsPending.hidden = false;
      if (state.preview) {
        dom.metricsPending.textContent = '本次渲染响应未包含结果度量；请重新渲染以获取结果列。';
      } else if (state.renderState === 'rendering' || state.uploading) {
        dom.metricsPending.textContent = '正在计算结果度量…';
      } else if (state.renderState === 'error') {
        dom.metricsPending.textContent = '渲染失败；结果列将在渲染成功后填入（当前仅显示源图度量）。';
      } else if (state.exporting) {
        dom.metricsPending.textContent = '正在导出；完成后会自动渲染并填入结果列。';
      } else {
        dom.metricsPending.textContent = '已显示源图度量；结果列会在渲染成功后填入。';
      }
    } else {
      dom.metricsPending.hidden = true;
      dom.metricsPending.textContent = '';
    }

    const keyFragment = document.createDocumentFragment();
    for (const name of KEY_METRICS) keyFragment.append(buildMetricRow(name, source, result));
    dom.keyMetricsBody.replaceChildren(keyFragment);

    const allFragment = document.createDocumentFragment();
    const known = new Set(METRIC_ORDER);
    const extras = [];
    for (const profile of [source, result]) {
      if (!profile) continue;
      for (const key of Object.keys(profile)) {
        if (!known.has(key) && !extras.includes(key)) extras.push(key);
      }
    }
    let count = 0;
    for (const group of METRIC_GROUPS) {
      const keys = METRIC_ORDER.filter((name) => name.startsWith(group.prefix));
      if (!keys.length) continue;
      allFragment.append(buildMetricGroupRow(`${group.title} · ${keys.length} 项`));
      for (const name of keys) {
        allFragment.append(buildMetricRow(name, source, result));
        count += 1;
      }
    }
    if (extras.length) {
      allFragment.append(buildMetricGroupRow(`其他度量 · ${extras.length} 项`));
      for (const name of extras) {
        allFragment.append(buildMetricRow(name, source, result));
        count += 1;
      }
    }
    dom.allMetricsBody.replaceChildren(allFragment);
    dom.allMetricsCount.textContent = String(count);
  }

  function syncResultSections() {
    renderNodes();
    renderPlan();
    renderWarnings();
    renderMetrics();
  }

  function refreshAll() {
    syncError();
    syncControls();
    syncCompare();
    syncStatus();
    syncResultSections();
  }

  // ------------------------------------------------------------------
  // 动态内容：预设 / 偏好 / 子风格 / 参考库 / 说明
  // ------------------------------------------------------------------

  function normalizeLooks(raw) {
    const looks = [];
    if (!Array.isArray(raw)) return looks;
    for (const item of raw) {
      if (!isPlainObject(item)) continue;
      const name = safeText(item.name).trim();
      if (!name || looks.some((look) => look.name === name)) continue;
      looks.push({
        name,
        display_name: safeText(item.display_name).trim() || name,
        description: safeText(item.description).trim(),
      });
    }
    return looks;
  }

  function normalizePreferenceFields(raw) {
    const fields = [];
    if (Array.isArray(raw)) {
      for (const item of raw) {
        const name = safeText(item).trim();
        if (name && !fields.includes(name)) fields.push(name);
      }
    }
    return fields.length ? fields : FALLBACK_PREFERENCE_FIELDS.slice();
  }

  function normalizeStrengthRange(raw) {
    let min = FALLBACK_STRENGTH_RANGE[0];
    let max = FALLBACK_STRENGTH_RANGE[1];
    if (Array.isArray(raw) && raw.length >= 2) {
      const first = toFiniteNumber(raw[0], min);
      const second = toFiniteNumber(raw[1], max);
      if (second > first) {
        min = first;
        max = second;
      }
    }
    return [min, max];
  }

  function normalizeLimits(raw) {
    const source = isPlainObject(raw) ? raw : {};
    return {
      max_upload_bytes: toPositiveInt(source.max_upload_bytes, FALLBACK_LIMITS.max_upload_bytes),
      max_image_pixels: toPositiveInt(source.max_image_pixels, FALLBACK_LIMITS.max_image_pixels),
      max_image_side: toPositiveInt(source.max_image_side, FALLBACK_LIMITS.max_image_side),
      max_sessions: toPositiveInt(source.max_sessions, FALLBACK_LIMITS.max_sessions),
      max_temp_bytes: toPositiveInt(source.max_temp_bytes, FALLBACK_LIMITS.max_temp_bytes),
      max_concurrent_renders: toPositiveInt(source.max_concurrent_renders, FALLBACK_LIMITS.max_concurrent_renders),
      preview_max_side: toPositiveInt(source.preview_max_side, FALLBACK_LIMITS.preview_max_side),
      preview_quality: clamp(Math.round(toFiniteNumber(source.preview_quality, FALLBACK_LIMITS.preview_quality)), 1, 100),
      export_jpeg_quality: clamp(
        Math.round(toFiniteNumber(source.export_jpeg_quality, FALLBACK_LIMITS.export_jpeg_quality)),
        EXPORT_QUALITY_MIN,
        EXPORT_QUALITY_MAX
      ),
    };
  }

  function normalizeExportFormats(features) {
    if (!isPlainObject(features) || !Array.isArray(features.export_formats)) return ['jpeg', 'png'];
    const formats = [];
    for (const item of features.export_formats) {
      const name = safeText(item).trim().toLowerCase();
      if ((name === 'jpeg' || name === 'png') && !formats.includes(name)) formats.push(name);
    }
    return formats;
  }

  function renderLookOptions() {
    dom.lookSelect.replaceChildren();
    for (const look of state.looks) {
      const option = document.createElement('option');
      option.value = look.name;
      option.textContent = look.display_name || look.name;
      if (look.description) option.title = look.description;
      dom.lookSelect.append(option);
    }
  }

  function buildPreferenceControls() {
    state.prefControls = new Map();
    dom.preferenceList.replaceChildren();
    const limit = state.preferenceLimit;
    const usedIds = new Set();

    state.preferenceFields.forEach((field, index) => {
      const baseId = `pref-${field.replace(/[^A-Za-z0-9_-]/g, '_') || 'field'}`;
      let inputId = baseId;
      if (usedIds.has(inputId)) inputId = `${baseId}-${index}`;
      usedIds.add(inputId);

      const row = createEl('div', 'slider-row');
      const label = createEl('label', 'slider-row__label', PREFERENCE_LABELS[field] || field);
      label.htmlFor = inputId;

      const input = document.createElement('input');
      input.type = 'range';
      input.id = inputId;
      input.className = 'slider-row__range';
      input.setAttribute('data-pref', field);
      input.min = String(-limit);
      input.max = String(limit);
      input.step = '0.01';
      input.value = '0';
      if (PREFERENCE_HINTS[field]) input.title = PREFERENCE_HINTS[field];

      const output = document.createElement('output');
      output.className = 'slider-row__value';
      output.id = `${inputId}-value`;
      output.setAttribute('for', inputId);
      output.textContent = '0.00';

      row.append(label, input, output);
      dom.preferenceList.append(row);
      state.prefControls.set(field, { input, output });
    });
  }

  function referenceNameMap() {
    const map = new Map();
    for (const ref of state.references) {
      if (!isPlainObject(ref)) continue;
      const id = safeText(ref.id).trim();
      if (!id) continue;
      map.set(id, safeText(ref.person).trim() || safeText(ref.display_name).trim() || id);
    }
    return map;
  }

  function addMetaRow(list, term, value) {
    const row = createEl('div', 'meta-list__row');
    row.append(createEl('dt', '', term), createEl('dd', '', value));
    list.append(row);
  }

  function buildSubstyleCard(item) {
    const card = createEl('article', 'substyle-card');
    const status = safeText(item.implementation_status).trim() || 'unknown';
    const isConstraintsOnly = status === 'constraints_only';

    const head = createEl('header', 'substyle-card__head');
    head.append(createEl('h3', 'substyle-card__title', safeText(item.display_name).trim() || safeText(item.id).trim() || '未命名子风格'));
    head.append(createEl('span', `badge ${isConstraintsOnly ? 'badge--outline' : 'badge--accent'}`, isConstraintsOnly ? 'constraints_only · 当前无配方' : status));
    card.append(head);

    const summary = safeText(item.summary).trim();
    if (summary) card.append(createEl('p', 'substyle-card__summary', summary));

    const referenceNames = [];
    if (Array.isArray(item.references)) {
      for (const ref of item.references) {
        if (isPlainObject(ref) && safeText(ref.person).trim()) referenceNames.push(safeText(ref.person).trim());
        else if (typeof ref === 'string' && ref.trim()) referenceNames.push(ref.trim());
      }
    }
    if (!referenceNames.length && Array.isArray(item.reference_ids)) {
      const nameMap = referenceNameMap();
      for (const id of item.reference_ids) {
        const key = safeText(id).trim();
        if (key) referenceNames.push(nameMap.get(key) || key);
      }
    }
    const uniqueReferences = Array.from(new Set(referenceNames));

    const masks = Array.isArray(item.required_masks)
      ? item.required_masks.map((role) => {
          const key = safeText(role).trim();
          if (!key) return '';
          return MASK_ROLE_LABELS[key] ? `${MASK_ROLE_LABELS[key]}（${key}）` : key;
        }).filter(Boolean)
      : [];

    const metaList = createEl('dl', 'meta-list');
    addMetaRow(metaList, '参考来源', uniqueReferences.length ? uniqueReferences.join('、') : '—');
    addMetaRow(metaList, '所需蒙版', masks.length ? masks.join('、') : '无');
    card.append(metaList);

    const constraintNote = isConstraintsOnly
      ? '仅参考与约束：当前无配方，不会应用到渲染；度量只用于校准 / 观察，不代表审美评分。'
      : `状态：${status}；本工作台不会自动套用子风格。`;
    card.append(createEl('p', 'inline-note', constraintNote));

    const serverNote = safeText(item.note).trim();
    const metrics = Array.isArray(item.key_metrics) ? item.key_metrics.filter((key) => typeof key === 'string' && key.trim()) : [];
    const calibrationNote = safeText(item.calibration_note).trim();
    const notes = safeText(item.notes).trim();
    if (metrics.length || calibrationNote || notes || serverNote) {
      const details = createEl('details', 'details');
      const summaryLabel = metrics.length ? `展开关键度量与说明（${metrics.length} 项）` : '展开校准提示与说明';
      details.append(createEl('summary', 'details__summary', summaryLabel));
      if (metrics.length) {
        const tags = createEl('ul', 'tag-list');
        for (const key of metrics) {
          const tag = createEl('li', 'tag');
          tag.append(createEl('span', '', METRIC_LABELS[key] || key));
          if (METRIC_LABELS[key]) tag.append(createEl('code', '', key));
          tags.append(tag);
        }
        details.append(tags);
      }
      if (calibrationNote) details.append(createEl('p', 'substyle-card__note', `校准提示：${calibrationNote}`));
      if (serverNote) details.append(createEl('p', 'substyle-card__note', `说明：${serverNote}`));
      if (notes) details.append(createEl('p', 'substyle-card__note', `备注：${notes}`));
      card.append(details);
    }
    return card;
  }

  function renderSubstyles() {
    dom.substyleList.replaceChildren();
    const list = Array.isArray(state.substyles) ? state.substyles.filter(isPlainObject) : [];
    if (!list.length) {
      dom.substyleList.append(createEl('p', 'empty-hint', '未加载到子风格定义。'));
      return;
    }
    for (const item of list) dom.substyleList.append(buildSubstyleCard(item));
  }

  function renderReferences() {
    dom.referenceList.replaceChildren();
    const refs = Array.isArray(state.references) ? state.references.filter(isPlainObject) : [];
    if (!refs.length) {
      dom.referenceList.append(createEl('p', 'empty-hint', '未加载到参考来源元数据。'));
      return;
    }
    for (const ref of refs) {
      const card = createEl('article', 'ref-card');
      const head = createEl('header', 'ref-card__head');
      head.append(createEl('h3', 'ref-card__title', safeText(ref.person).trim() || safeText(ref.display_name).trim() || safeText(ref.id).trim() || '参考来源'));
      const typeLabel = safeText(ref.account_type_label).trim() || ACCOUNT_TYPE_FALLBACK[safeText(ref.account_type).trim()] || safeText(ref.account_type).trim();
      if (typeLabel) head.append(createEl('span', 'badge badge--muted', typeLabel));
      card.append(head);
      const focus = safeText(ref.focus).trim();
      if (focus) card.append(createEl('p', 'ref-card__focus', focus));
      dom.referenceList.append(card);
    }
  }

  function renderMetaNotes() {
    dom.metaNotes.replaceChildren();
    if (!state.notes.length) {
      dom.metaNotes.hidden = true;
      return;
    }
    dom.metaNotes.hidden = false;
    for (const note of state.notes) dom.metaNotes.append(createEl('li', '', note));
  }

  function applyMetaTexts() {
    const meta = isPlainObject(state.meta) ? state.meta : {};
    const version = safeText(meta.version).trim();
    if (version) {
      dom.versionChip.hidden = false;
      dom.versionChip.textContent = `v${version}`;
      dom.versionChip.title = `工作台版本 ${version}`;
    } else {
      dom.versionChip.hidden = true;
      dom.versionChip.textContent = '';
    }
    const name = safeText(meta.name).trim();
    if (name) document.title = `${name} · 本地调色台`;

    const limits = state.limits;
    dom.uploadLimits.textContent = `支持 JPG / JPEG / PNG / WebP / BMP / TIFF；单张 ≤ ${formatBytes(limits.max_upload_bytes)} · ≤ ${limits.max_image_pixels} 像素（单边 ≤ ${limits.max_image_side}）；本地处理 · 原图只读。`;
    dom.exportHint.textContent = `预览长边 ≤ ${limits.preview_max_side} px（降分辨率近似，JPEG 预览质量 ${limits.preview_quality}）；导出才按完整分辨率渲染，JPEG 质量默认 ${limits.export_jpeg_quality}（${EXPORT_QUALITY_MIN}–${EXPORT_QUALITY_MAX} 可调）。CPU 上大图导出可能需要数十秒。`;
    dom.exportQuality.min = String(EXPORT_QUALITY_MIN);
    dom.exportQuality.max = String(EXPORT_QUALITY_MAX);
    dom.exportQuality.value = String(state.exportQuality);
    dom.exportQualityValue.textContent = String(state.exportQuality);

    dom.autoMaskUnavailable.hidden = featureEnabled('auto_mask');
    dom.clarityUnavailable.hidden = featureEnabled('clarity');
    dom.splitUnavailable.hidden = featureEnabled('split_tone');
    dom.exportUnavailable.hidden = state.exportFormats.length > 0;

    for (const button of dom.exportButtons) {
      const format = button.getAttribute('data-export-format');
      button.hidden = !exportFormatAllowed(format);
    }
    dom.exportQualityRow.hidden = !exportFormatAllowed('jpeg');
  }

  function applyMetaData(raw) {
    const looks = normalizeLooks(raw.looks);
    if (!looks.length) {
      throw new ApiError('服务端配置缺少有效的预设列表，无法启动工作台。', 200, 'bad-meta');
    }
    const preferenceFields = normalizePreferenceFields(raw.preference_fields);
    const preferenceLimit = Math.abs(toFiniteNumber(raw.preference_limit, FALLBACK_PREFERENCE_LIMIT)) || FALLBACK_PREFERENCE_LIMIT;
    const strengthRange = normalizeStrengthRange(raw.strength_range);
    const limits = normalizeLimits(raw.limits);
    const features = isPlainObject(raw.features) ? raw.features : {};
    const exportFormats = normalizeExportFormats(features);

    state.meta = raw;
    state.looks = looks;
    state.preferenceFields = preferenceFields;
    state.preferenceLimit = preferenceLimit;
    state.strengthRange = strengthRange;
    state.substyles = Array.isArray(raw.substyles) ? raw.substyles : [];
    state.references = Array.isArray(raw.references) ? raw.references : [];
    state.notes = Array.isArray(raw.notes) ? raw.notes.filter((note) => typeof note === 'string' && note.trim()) : [];
    state.limits = limits;
    state.features = features;
    state.exportFormats = exportFormats;

    renderLookOptions();
    buildPreferenceControls();
    renderSubstyles();
    renderReferences();
    renderMetaNotes();
    state.exportQuality = defaultQuality();
    resetConfigToDefaults();
    applyMetaTexts();
  }

  // ------------------------------------------------------------------
  // 配置变更 / 渲染调度
  // ------------------------------------------------------------------

  function clearRenderTimer() {
    if (state.renderTimer) {
      window.clearTimeout(state.renderTimer);
      state.renderTimer = 0;
    }
  }

  function scheduleRender(delay) {
    if (!state.sessionId) return;
    clearRenderTimer();
    state.renderDirty = true;
    state.renderPending = true;

    if (state.uploading) {
      state.renderPendingAfterUpload = true;
      syncCompare();
      syncStatus();
      return;
    }
    if (state.exporting) {
      state.renderPendingAfterExport = true;
      syncCompare();
      syncStatus();
      return;
    }

    syncCompare();
    syncStatus();
    const wait = Math.max(0, toFiniteNumber(delay, DEBOUNCE_MS));
    state.renderTimer = window.setTimeout(() => {
      state.renderTimer = 0;
      if (state.uploading) {
        state.renderPendingAfterUpload = true;
        syncCompare();
        syncStatus();
        return;
      }
      if (state.exporting) {
        state.renderPendingAfterExport = true;
        syncCompare();
        syncStatus();
        return;
      }
      if (state.renderInFlight) {
        // 预览渲染单飞：不并发发新请求，只保留最新待发配置，等当前请求结束再补渲染。
        syncCompare();
        syncStatus();
        return;
      }
      void renderNow();
    }, wait);
  }

  function onConfigChanged() {
    state.configRevision += 1;
    syncControls();
    scheduleRender(DEBOUNCE_MS);
    if (!state.sessionId) {
      syncCompare();
      syncStatus();
    }
  }

  function requestManualRender() {
    if (!state.sessionId || state.metaStatus !== 'ready') return;
    if (state.uploading || state.exporting) return;
    if (state.renderInFlight || state.renderState === 'rendering') return;
    clearRenderTimer();
    state.renderPending = true;
    void renderNow();
  }

  async function renderNow() {
    if (!state.sessionId || isPlaceholderToken(state.token)) return;
    if (state.uploading || state.exporting) {
      state.renderPending = true;
      state.renderDirty = true;
      if (state.exporting) state.renderPendingAfterExport = true;
      syncCompare();
      syncStatus();
      return;
    }
    if (state.metaStatus !== 'ready') return;
    if (state.renderInFlight) {
      state.renderPending = true;
      syncCompare();
      syncStatus();
      return;
    }

    clearRenderTimer();
    const seq = ++state.renderSeq;
    const sessionAtStart = state.sessionId;
    const revisionAtStart = state.configRevision;
    const controller = new AbortController();
    state.renderAbort = controller;
    state.renderInFlight = true;
    state.renderPending = false;
    state.renderState = 'rendering';
    state.renderDirty = true;
    clearError('render');
    const payload = buildRenderPayload();
    refreshAll();

    try {
      const data = await requestJson('/api/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (seq !== state.renderSeq || state.sessionId !== sessionAtStart) return;
      if (!isImageDataUrl(data.preview)) {
        throw new ApiError('渲染响应缺少有效的预览图。', 200, 'bad-render');
      }

      state.preview = data.preview;
      state.previewWidth = toPositiveInt(data.preview_width, 0);
      state.previewHeight = toPositiveInt(data.preview_height, 0);
      state.width = toPositiveInt(data.width, 0) || state.sourceWidth;
      state.height = toPositiveInt(data.height, 0) || state.sourceHeight;
      state.nodes = Array.isArray(data.nodes) ? data.nodes : [];
      state.autoPlan = isPlainObject(data.auto_plan) ? data.auto_plan : null;
      if (isPlainObject(data.source_profile)) state.sourceProfile = data.source_profile;
      state.resultProfile = isPlainObject(data.result_profile) ? data.result_profile : null;
      state.warnings = Array.isArray(data.warnings)
        ? data.warnings.filter((item) => typeof item === 'string' && item.trim())
        : [];
      state.renderAbort = null;
      state.renderInFlight = false;
      state.renderState = 'ready';
      const needsFollowup = revisionAtStart !== state.configRevision || state.renderPending;
      state.renderPending = false;
      state.renderDirty = needsFollowup;
      setImageSource(dom.resultImage, state.preview);
      document.body.dataset.hasResult = 'true';

      clearError('render');
      refreshAll();
      if (needsFollowup && !state.uploading && !state.exporting) {
        scheduleRender(0);
      }
    } catch (error) {
      if (isAbortError(error)) {
        if (seq === state.renderSeq) {
          state.renderAbort = null;
          state.renderInFlight = false;
          if (state.renderState === 'rendering') state.renderState = 'idle';
          refreshAll();
        }
        return;
      }
      if (seq !== state.renderSeq || state.sessionId !== sessionAtStart) return;
      state.renderAbort = null;
      state.renderInFlight = false;
      state.renderState = 'error';
      const needsFollowup = revisionAtStart !== state.configRevision || state.renderPending;
      state.renderPending = false;
      state.renderDirty = true;
      const message = humanizeError(error, '渲染失败，请重试。');
      showError('render', message);
      refreshAll();
      if (needsFollowup && !state.uploading && !state.exporting) {
        scheduleRender(0);
      }
    }
  }

  // ------------------------------------------------------------------
  // 上传 / 会话
  // ------------------------------------------------------------------

  function setImageSource(image, source) {
    if (!image) return;
    if (image.getAttribute('src') !== source) image.src = source;
  }

  function releaseSession(sessionId) {
    if (!sessionId || isPlaceholderToken(state.token)) return;
    try {
      fetch(`/api/session/${encodeURIComponent(sessionId)}`, {
        method: 'DELETE',
        headers: { 'X-Studio-Token': state.token },
        keepalive: true,
        cache: 'no-store',
      }).catch(() => { /* 尽力清理；服务关闭时也会统一清理 */ });
    } catch (_) {
      // 忽略网络错误。
    }
  }

  function openFilePicker() {
    if (state.exporting) {
      showError('upload', '正在导出成片，请稍候再更换照片。');
      return;
    }
    if (state.metaStatus !== 'ready') {
      if (state.metaStatus === 'error') showError('meta', state.metaError || '工作台配置尚未加载，请点击“重试加载配置”。');
      return;
    }
    try {
      dom.fileInput.click();
    } catch (_) {
      showError('upload', '无法打开文件选择器，请重试，或直接把照片拖入页面。');
    }
  }

  function handleFile(file) {
    if (!file) {
      showError('upload', '未检测到文件，请重新选择或拖入照片。');
      return;
    }
    if (state.exporting) {
      showError('upload', '正在导出成片，请稍候再更换照片。');
      return;
    }
    if (state.metaStatus !== 'ready') {
      showError('upload', '工作台配置尚未就绪，请稍候或刷新页面后重试。');
      return;
    }
    const name = safeText(file.name).trim() || 'photo.jpg';
    const extension = getExtension(name);
    if (!ALLOWED_EXTENSIONS.includes(extension)) {
      const detail = extension ? `不支持的文件格式：.${extension}` : '无法识别文件格式（缺少扩展名）';
      const message = `${detail}。仅支持 JPG / JPEG / PNG / WebP / BMP / TIFF。`;
      setUploadStatus(`上传失败：${message}`, 'error');
      showError('upload', message);
      return;
    }
    if (typeof file.size === 'number' && file.size === 0) {
      const message = '文件为空（0 字节），请重新选择照片。';
      setUploadStatus(`上传失败：${message}`, 'error');
      showError('upload', message);
      return;
    }
    const maxBytes = toFiniteNumber(state.limits.max_upload_bytes, FALLBACK_LIMITS.max_upload_bytes);
    if (typeof file.size === 'number' && file.size > maxBytes) {
      const message = `文件过大（${formatBytes(file.size)}），单张上限为 ${formatBytes(maxBytes)}。`;
      setUploadStatus(`上传失败：${message}`, 'error');
      showError('upload', message);
      return;
    }
    void uploadFile(file, name);
  }

  function applySession(data, submittedName) {
    clearRenderTimer();
    if (state.renderAbort) {
      try { state.renderAbort.abort(); } catch (_) { /* 忽略 */ }
      state.renderAbort = null;
    }
    state.renderSeq += 1;
    state.renderInFlight = false;
    state.renderPending = false;

    state.sessionId = String(data.session_id);
    state.filename = safeText(data.filename).trim() || submittedName || 'photo.jpg';
    state.sourcePreview = data.source_preview;
    state.sourceProfile = isPlainObject(data.source_profile) ? data.source_profile : null;
    state.sourceWidth = toPositiveInt(data.width, 0);
    state.sourceHeight = toPositiveInt(data.height, 0);

    state.preview = '';
    state.previewWidth = 0;
    state.previewHeight = 0;
    state.width = 0;
    state.height = 0;
    state.nodes = [];
    state.autoPlan = null;
    state.resultProfile = null;
    state.warnings = [];
    state.renderState = 'idle';
    state.renderDirty = false;
    state.renderPendingAfterUpload = false;
    state.renderPendingAfterExport = false;
    state.compareMode = 'result';
    state.holdSource = false;

    setImageSource(dom.sourceImage, state.sourcePreview);
    dom.resultImage.removeAttribute('src');

    dom.fileCard.hidden = false;
    dom.fileName.textContent = state.filename;
    const dims = state.sourceWidth && state.sourceHeight ? `${state.sourceWidth} × ${state.sourceHeight}` : '尺寸未知';
    dom.fileMeta.textContent = `${dims} · 原图只读 · 本机会话`;
    dom.fileState.textContent = '已载入';

    clearLastExport();
    setExportStatus('尚未导出。导出会按当前配置生成完整分辨率成片并下载到本机。', 'idle');
    document.body.dataset.hasResult = 'false';
  }

  async function uploadFile(file, name) {
    clearError();
    const seq = ++state.uploadSeq;
    const hadTimer = Boolean(state.renderTimer);
    clearRenderTimer();
    state.renderPendingAfterUpload = hadTimer || (state.renderDirty && state.renderState !== 'rendering');
    if (state.uploadAbort) {
      try { state.uploadAbort.abort(); } catch (_) { /* 忽略 */ }
    }
    const controller = new AbortController();
    state.uploadAbort = controller;
    state.uploading = true;
    state.uploadName = name;
    setUploadStatus(`正在上传并分析「${name}」…`, 'busy');
    syncControls();
    syncCompare();
    syncStatus();

    try {
      const response = await fetch('/api/session', {
        method: 'POST',
        headers: {
          'X-Studio-Token': state.token,
          'Content-Type': safeText(file.type) || 'application/octet-stream',
          'X-Filename': encodeURIComponent(name),
        },
        body: file,
        signal: controller.signal,
        cache: 'no-store',
      });
      if (seq !== state.uploadSeq) return;
      if (!response.ok) throw await readErrorResponse(response);

      let data;
      try {
        data = await response.json();
      } catch (_) {
        throw new ApiError('服务端返回了无法解析的响应。', response.status, 'bad-json');
      }
      if (seq !== state.uploadSeq) return;
      if (!isPlainObject(data)) throw new ApiError('服务端返回了意外的响应格式。', response.status, 'bad-shape');
      if (data.ok === false) {
        const message = isPlainObject(data.error) && typeof data.error.message === 'string' && data.error.message.trim()
          ? data.error.message.trim()
          : '上传未成功。';
        throw new ApiError(message, response.status, isPlainObject(data.error) ? data.error.code : '');
      }
      if (typeof data.session_id !== 'string' || !data.session_id.trim()) {
        throw new ApiError('服务端响应缺少会话 ID，请重试。', response.status, 'bad-upload');
      }
      if (!isImageDataUrl(data.source_preview)) {
        throw new ApiError('服务端响应缺少有效的原图预览，请重试。', response.status, 'bad-upload');
      }

      const oldSessionId = state.sessionId;
      applySession(data, name);
      if (oldSessionId && oldSessionId !== state.sessionId) releaseSession(oldSessionId);

      state.uploading = false;
      state.uploadAbort = null;
      state.uploadName = '';
      const dims = state.sourceWidth && state.sourceHeight ? ` · ${state.sourceWidth} × ${state.sourceHeight}` : '';
      setUploadStatus(`已载入「${state.filename}」${dims} · 原图只读`, 'ok');
      clearError();
      refreshAll();
      scheduleRender(0);
    } catch (error) {
      if (isAbortError(error)) {
        if (seq === state.uploadSeq) {
          state.uploading = false;
          state.uploadAbort = null;
          state.uploadName = '';
          refreshAll();
        }
        return;
      }
      if (seq !== state.uploadSeq) return;
      state.uploading = false;
      state.uploadAbort = null;
      state.uploadName = '';
      const message = humanizeError(error, '上传失败，请重试。');
      setUploadStatus(`上传失败：${message}`, 'error');
      showError('upload', message);
      const pending = state.renderPendingAfterUpload;
      state.renderPendingAfterUpload = false;
      refreshAll();
      if (state.sessionId && (pending || (state.renderDirty && state.renderState !== 'rendering'))) {
        scheduleRender(0);
      }
    }
  }

  // ------------------------------------------------------------------
  // 导出
  // ------------------------------------------------------------------

  function clearLastExport() {
    if (state.lastExport && state.lastExport.url) {
      try { URL.revokeObjectURL(state.lastExport.url); } catch (_) { /* 忽略 */ }
    }
    state.lastExport = null;
    dom.downloadRow.hidden = true;
    dom.downloadInfo.textContent = '';
    dom.downloadLink.hidden = true;
    dom.downloadLink.setAttribute('href', '#');
    dom.downloadLink.removeAttribute('download');
  }

  function storeLastExport(info) {
    if (state.lastExport && state.lastExport.url && state.lastExport.url !== info.url) {
      try { URL.revokeObjectURL(state.lastExport.url); } catch (_) { /* 忽略 */ }
    }
    state.lastExport = info;
    dom.downloadRow.hidden = false;
    dom.downloadInfo.textContent = `${info.filename} · ${formatLabel(info.format)} · ${formatBytes(info.size)}`;
    dom.downloadLink.href = info.url;
    dom.downloadLink.setAttribute('download', info.filename);
    dom.downloadLink.hidden = false;
  }

  function triggerDownload(url, filename) {
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    anchor.rel = 'noopener';
    anchor.className = 'visually-hidden';
    document.body.appendChild(anchor);
    try {
      anchor.click();
    } finally {
      anchor.remove();
    }
  }

  function filenameFromDisposition(header) {
    const value = safeText(header).trim();
    if (!value) return '';
    const star = /filename\*\s*=\s*([^;]+)/i.exec(value);
    if (star) {
      let raw = star[1].trim().replace(/^["']|["']$/g, '');
      const match = /^UTF-8''(.+)$/i.exec(raw);
      if (match) raw = match[1];
      try {
        const decoded = decodeURIComponent(raw);
        if (decoded) return decoded;
      } catch (_) {
        // 解码失败时退回普通 filename 解析。
      }
    }
    const quoted = /filename\s*=\s*"((?:[^"\\]|\\.)*)"/i.exec(value);
    if (quoted) return quoted[1].replace(/\\(.)/g, '$1');
    const plain = /filename\s*=\s*([^;]+)/i.exec(value);
    if (plain) return plain[1].trim().replace(/^["']|["']$/g, '');
    return '';
  }

  function sanitizeDownloadName(name) {
    let out = safeText(name).replace(/^.*[\\/]/, '');
    out = out.replace(/[\u0000-\u001f\u007f]/g, '').replace(/[<>:"|?*]/g, '_').trim();
    if (out.length > 120) out = out.slice(0, 120);
    return out.replace(/^\.+/, '');
  }

  function resolveExportFilename(disposition, originalFilename, format) {
    const extension = format === 'png' ? 'png' : 'jpg';
    const fromHeader = filenameFromDisposition(disposition);
    const safeHeader = fromHeader ? sanitizeDownloadName(fromHeader) : '';
    if (safeHeader) return safeHeader;

    let stem = safeText(originalFilename).trim().replace(/^.*[\\/]/, '');
    const dot = stem.lastIndexOf('.');
    if (dot > 0) stem = stem.slice(0, dot);
    stem = stem.replace(/[^A-Za-z0-9._-]+/g, '').replace(/^\.+|\.+$/g, '');
    if (!stem) stem = 'photo';
    stem = stem.slice(0, 64);
    return `studio_${stem}_edited.${extension}`;
  }

  async function exportCurrent(formatArg) {
    const format = formatArg === 'png' ? 'png' : 'jpeg';
    if (state.exporting) return;
    if (!state.sessionId) {
      const message = '请先上传照片，再导出成片。';
      setExportStatus(message, 'error');
      showError('export', message);
      return;
    }
    if (state.metaStatus !== 'ready') {
      showError('export', '工作台配置尚未就绪，无法导出。');
      return;
    }
    if (state.uploading) {
      showError('export', '照片仍在上传，请稍候再导出。');
      return;
    }
    if (state.renderInFlight || state.renderState === 'rendering') {
      showError('export', '预览仍在渲染，请等待当前渲染完成后再导出。');
      return;
    }
    if (!exportFormatAllowed(format)) {
      showError('export', '服务端未启用该导出格式。');
      return;
    }

    clearError();
    clearRenderTimer();
    state.renderPendingAfterExport = state.renderDirty || state.renderPending;
    state.renderPending = false;
    state.exporting = true;
    state.exportFormat = format;
    const seq = ++state.exportSeq;
    const controller = new AbortController();
    state.exportAbort = controller;
    const sessionAtStart = state.sessionId;
    const startedFilename = state.filename;

    setExportStatus(`正在按当前配置导出 ${formatLabel(format)}（完整分辨率）…`, 'busy');
    syncControls();
    syncCompare();
    syncStatus();

    try {
      const response = await fetch('/api/export', {
        method: 'POST',
        headers: {
          'X-Studio-Token': state.token,
          'Content-Type': 'application/json',
          Accept: format === 'png' ? 'image/png' : 'image/jpeg',
        },
        body: JSON.stringify(buildExportPayload(format)),
        signal: controller.signal,
        cache: 'no-store',
      });
      if (seq !== state.exportSeq) return;
      if (!response.ok) throw await readErrorResponse(response);

      const contentType = (response.headers.get('content-type') || '').toLowerCase();
      const expectedType = format === 'png' ? 'image/png' : 'image/jpeg';
      if (!contentType.startsWith(expectedType)) {
        let message = `导出响应格式异常（期望 ${expectedType}，实际 ${contentType || '未知'}）。`;
        try {
          const data = await response.json();
          if (isPlainObject(data) && isPlainObject(data.error) && typeof data.error.message === 'string' && data.error.message.trim()) {
            message = data.error.message.trim();
          }
        } catch (_) {
          // 非 JSON：保留通用提示。
        }
        throw new ApiError(message, response.status || 500, 'bad-export');
      }

      const blob = await response.blob();
      if (seq !== state.exportSeq) return;
      if (!blob || blob.size === 0) throw new ApiError('导出结果为空，请重试。', 500, 'empty-export');

      const filename = resolveExportFilename(response.headers.get('content-disposition'), startedFilename, format);
      const url = URL.createObjectURL(blob);
      triggerDownload(url, filename);
      storeLastExport({ url, filename, format, size: blob.size });

      const dims = state.width && state.height
        ? `${state.width} × ${state.height}`
        : (state.sourceWidth && state.sourceHeight ? `${state.sourceWidth} × ${state.sourceHeight}` : '完整分辨率');
      state.exporting = false;
      state.exportAbort = null;
      state.exportFormat = '';
      setExportStatus(`导出完成：${filename} · ${formatLabel(format)} · ${dims} · ${formatBytes(blob.size)}。下载已开始，可在下方再次下载。`, 'ok');

      const pending = state.renderPendingAfterExport;
      state.renderPendingAfterExport = false;
      syncControls();
      syncCompare();
      syncStatus();
      if (pending && state.sessionId && state.sessionId === sessionAtStart && !state.uploading && !state.renderInFlight) {
        scheduleRender(0);
      }
    } catch (error) {
      if (isAbortError(error)) {
        if (seq === state.exportSeq) {
          state.exporting = false;
          state.exportAbort = null;
          state.exportFormat = '';
          syncControls();
          syncCompare();
          syncStatus();
        }
        return;
      }
      if (seq !== state.exportSeq) return;
      state.exporting = false;
      state.exportAbort = null;
      state.exportFormat = '';
      const message = humanizeError(error, '导出失败，请重试。');
      showError('export', message);
      setExportStatus(`导出失败：${message}`, 'error');
      const pending = state.renderPendingAfterExport;
      state.renderPendingAfterExport = false;
      syncControls();
      syncCompare();
      syncStatus();
      if (pending && state.sessionId && state.sessionId === sessionAtStart && !state.uploading && !state.renderInFlight) {
        scheduleRender(0);
      }
    }
  }

  // ------------------------------------------------------------------
  // 重置
  // ------------------------------------------------------------------

  function resetAll() {
    if (state.exporting) {
      showError('general', '正在导出成片，请稍候再重置参数。');
      return;
    }
    clearRenderTimer();
    const wasInFlight = state.renderInFlight || state.renderState === 'rendering';
    if (wasInFlight) {
      // 预览已单飞：不中途打断服务端在途请求（避免紧接着的新请求收到 busy），
      // 只更新配置并保留待渲染标记；当前响应回来后会按重置后的配置补渲染。
      state.configRevision += 1;
      resetConfigToDefaults();
      state.exportQuality = defaultQuality();
      state.compareMode = 'result';
      state.holdSource = false;
      state.renderPending = true;
      state.renderDirty = true;
      state.renderPendingAfterUpload = Boolean(state.uploading);
      state.renderPendingAfterExport = false;
      clearError();
      syncControls();
      syncCompare();
      syncStatus();
      syncResultSections();
      return;
    }
    if (state.renderAbort) {
      try { state.renderAbort.abort(); } catch (_) { /* 忽略 */ }
      state.renderAbort = null;
    }
    state.renderSeq += 1;
    state.renderInFlight = false;
    state.renderPending = false;
    state.configRevision += 1;
    resetConfigToDefaults();
    state.exportQuality = defaultQuality();
    state.compareMode = 'result';
    state.holdSource = false;
    state.renderPendingAfterUpload = false;
    state.renderPendingAfterExport = false;
    state.renderDirty = false;
    if (state.renderState === 'rendering') state.renderState = 'idle';
    clearError();
    syncControls();
    syncCompare();
    syncStatus();

    if (state.sessionId) {
      if (state.uploading) {
        state.renderDirty = true;
        state.renderPendingAfterUpload = true;
        syncCompare();
        syncStatus();
      } else {
        void renderNow();
      }
    } else {
      state.renderDirty = false;
      syncCompare();
      syncStatus();
    }
    syncResultSections();
  }

  // ------------------------------------------------------------------
  // /api/meta 加载
  // ------------------------------------------------------------------

  function renderMetaUnavailable() {
    dom.uploadLimits.textContent = '配置未加载，上传已禁用。';
    dom.exportHint.textContent = '配置未加载，导出已禁用。';
    dom.substyleList.replaceChildren(createEl('p', 'empty-hint', '配置未加载，无法显示子风格定义。'));
    dom.referenceList.replaceChildren(createEl('p', 'empty-hint', '配置未加载，无法显示参考来源。'));
    dom.metaNotes.hidden = true;
    dom.metaNotes.replaceChildren();
  }

  async function loadMeta() {
    const seq = ++state.metaSeq;
    state.token = readToken();
    state.metaStatus = 'loading';
    state.metaError = '';
    setUploadStatus('正在加载工作台配置…', 'busy');
    clearError('meta');
    syncControls();
    syncStatus();

    if (isPlaceholderToken(state.token)) {
      state.metaStatus = 'error';
      state.metaError = '页面未注入会话令牌（studio-token）。请通过本地服务启动并打开页面，而不是直接打开静态文件；若已通过服务打开，请刷新页面重试。';
      setUploadStatus('配置不可用：缺少会话令牌。', 'error');
      renderMetaUnavailable();
      showError('meta', state.metaError);
      refreshAll();
      return;
    }

    try {
      const data = await requestJson('/api/meta', { method: 'GET' });
      if (seq !== state.metaSeq) return;
      applyMetaData(data);
      if (seq !== state.metaSeq) return;
      state.metaStatus = 'ready';
      state.metaError = '';
      clearError();
      setUploadStatus('等待选择或拖入照片。', 'idle');
      if (!state.lastExport) setExportStatus('尚未导出。导出会按当前配置生成完整分辨率成片并下载到本机。', 'idle');
      refreshAll();
    } catch (error) {
      if (seq !== state.metaSeq) return;
      state.metaStatus = 'error';
      state.metaError = humanizeError(error, '工作台配置加载失败，请刷新页面重试。');
      state.meta = null;
      setUploadStatus('配置加载失败，请点击“重试加载配置”。', 'error');
      renderMetaUnavailable();
      showError('meta', state.metaError);
      refreshAll();
    }
  }

  // ------------------------------------------------------------------
  // 对比 / 按住原图 / 键盘
  // ------------------------------------------------------------------

  function setHoldSource(holding) {
    const next = Boolean(holding) && Boolean(state.sourcePreview);
    if (state.holdSource === next) return;
    state.holdSource = next;
    syncCompare();
  }

  function setCompareMode(mode) {
    if (!COMPARE_MODES.includes(mode)) return;
    if (!state.sourcePreview) return;
    state.compareMode = mode;
    state.holdSource = false;
    syncCompare();
  }

  function isInteractiveTarget(target) {
    if (!(target instanceof Element)) return false;
    return Boolean(target.closest('button, a, input, select, textarea, summary, [contenteditable=""], [contenteditable="true"], [role="button"], [role="link"]'));
  }

  function isTypingTarget(target) {
    if (!(target instanceof Element)) return false;
    return Boolean(target.closest('input, select, textarea, [contenteditable=""], [contenteditable="true"]'));
  }

  // ------------------------------------------------------------------
  // 事件绑定
  // ------------------------------------------------------------------

  function bindEvents() {
    dom.errorDismissBtn.addEventListener('click', () => clearError());

    // 选择照片
    for (const button of dom.chooseButtons) {
      button.addEventListener('click', openFilePicker);
    }
    dom.dropzone.addEventListener('click', (event) => {
      const target = event.target;
      if (target instanceof Element && target.closest('button')) return;
      openFilePicker();
    });
    dom.fileInput.addEventListener('change', () => {
      const file = dom.fileInput.files && dom.fileInput.files[0];
      dom.fileInput.value = '';
      if (file) handleFile(file);
    });
    dom.metaRetryBtn.addEventListener('click', () => { void loadMeta(); });

    // 渲染 / 导出 / 重置
    dom.renderBtn.addEventListener('click', requestManualRender);
    dom.resetBtn.addEventListener('click', resetAll);
    for (const button of dom.exportButtons) {
      button.addEventListener('click', () => {
        void exportCurrent(button.getAttribute('data-export-format') || 'jpeg');
      });
    }

    // 预设 / 强度 / 偏好
    dom.lookSelect.addEventListener('change', () => {
      const value = safeText(dom.lookSelect.value);
      if (!state.looks.some((look) => look.name === value)) return;
      state.config.look = value;
      onConfigChanged();
    });
    dom.strength.addEventListener('input', () => {
      const bounds = strengthBounds();
      state.config.strength = clamp(toFiniteNumber(dom.strength.value, STRENGTH_DEFAULT), bounds.min, bounds.max);
      onConfigChanged();
    });
    dom.preferenceList.addEventListener('input', (event) => {
      const target = event.target;
      if (!(target instanceof HTMLInputElement)) return;
      const field = target.getAttribute('data-pref');
      if (!field || !Object.prototype.hasOwnProperty.call(state.config.preference, field)) return;
      const limit = state.preferenceLimit;
      state.config.preference[field] = clamp(toFiniteNumber(target.value, 0), -limit, limit);
      onConfigChanged();
    });

    // 自动蒙版
    dom.autoMask.addEventListener('change', () => {
      if (!featureEnabled('auto_mask')) {
        dom.autoMask.checked = false;
        return;
      }
      state.config.autoMask = dom.autoMask.checked;
      onConfigChanged();
    });

    // 清晰度
    dom.clarityEnabled.addEventListener('change', () => {
      if (!featureEnabled('clarity')) {
        dom.clarityEnabled.checked = false;
        return;
      }
      state.config.clarity.enabled = dom.clarityEnabled.checked;
      onConfigChanged();
    });
    dom.clarityStrength.addEventListener('input', () => {
      state.config.clarity.strength = clamp(toFiniteNumber(dom.clarityStrength.value, CLARITY_DEFAULT.strength), CLARITY_BOUNDS.strength[0], CLARITY_BOUNDS.strength[1]);
      onConfigChanged();
    });
    dom.clarityRadius.addEventListener('input', () => {
      state.config.clarity.radius = clamp(toFiniteNumber(dom.clarityRadius.value, CLARITY_DEFAULT.radius), CLARITY_BOUNDS.radius[0], CLARITY_BOUNDS.radius[1]);
      onConfigChanged();
    });

    // 冷暖分离
    dom.splitEnabled.addEventListener('change', () => {
      if (!featureEnabled('split_tone')) {
        dom.splitEnabled.checked = false;
        return;
      }
      state.config.splitTone.enabled = dom.splitEnabled.checked;
      onConfigChanged();
    });
    dom.splitControls.addEventListener('input', (event) => {
      const target = event.target;
      if (!(target instanceof HTMLInputElement)) return;
      const key = target.getAttribute('data-split');
      if (!key || !Object.prototype.hasOwnProperty.call(SPLIT_BOUNDS, key)) return;
      const range = SPLIT_BOUNDS[key];
      state.config.splitTone[key] = clamp(toFiniteNumber(target.value, SPLIT_TONE_DEFAULT[key]), range[0], range[1]);
      onConfigChanged();
    });

    // 导出质量（不触发预览渲染）
    dom.exportQuality.addEventListener('input', () => {
      state.exportQuality = clamp(Math.round(toFiniteNumber(dom.exportQuality.value, defaultQuality())), EXPORT_QUALITY_MIN, EXPORT_QUALITY_MAX);
      dom.exportQualityValue.textContent = String(state.exportQuality);
      dom.exportQuality.value = String(state.exportQuality);
    });

    // 对比
    for (const button of dom.compareButtons) {
      button.addEventListener('click', () => setCompareMode(button.getAttribute('data-compare') || 'result'));
    }
    dom.holdSourceBtn.addEventListener('pointerdown', (event) => {
      if (!state.sourcePreview) return;
      if (event.button !== undefined && event.button !== 0) return;
      event.preventDefault();
      try { dom.holdSourceBtn.setPointerCapture(event.pointerId); } catch (_) { /* 忽略 */ }
      setHoldSource(true);
    });
    const releaseHold = () => setHoldSource(false);
    dom.holdSourceBtn.addEventListener('pointerup', releaseHold);
    dom.holdSourceBtn.addEventListener('pointercancel', releaseHold);
    dom.holdSourceBtn.addEventListener('pointerleave', releaseHold);
    dom.holdSourceBtn.addEventListener('lostpointercapture', releaseHold);
    dom.holdSourceBtn.addEventListener('keydown', (event) => {
      if (event.key === ' ' || event.key === 'Spacebar' || event.key === 'Enter') {
        event.preventDefault();
        if (!event.repeat) setHoldSource(true);
      }
    });
    dom.holdSourceBtn.addEventListener('keyup', (event) => {
      if (event.key === ' ' || event.key === 'Spacebar' || event.key === 'Enter') {
        event.preventDefault();
        setHoldSource(false);
      }
    });
    dom.holdSourceBtn.addEventListener('blur', releaseHold);
    dom.holdSourceBtn.addEventListener('contextmenu', (event) => {
      if (state.holdSource) event.preventDefault();
    });

    // 拖拽上传（整页可放置）
    document.addEventListener('dragenter', onDragEnter);
    document.addEventListener('dragover', onDragOver);
    document.addEventListener('dragleave', onDragLeave);
    document.addEventListener('drop', onDrop);

    // 键盘快捷键
    document.addEventListener('keydown', onGlobalKeyDown);
    document.addEventListener('keyup', onGlobalKeyUp);

    // 失焦 / 隐藏时释放“按住原图”
    window.addEventListener('blur', () => {
      dragDepth = 0;
      document.body.classList.remove('is-dragging');
      setHoldSource(false);
    });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) setHoldSource(false);
    });

    // 离开页面时尽力清理会话（bfcache 恢复时保留）
    window.addEventListener('pagehide', (event) => {
      setHoldSource(false);
      if (event.persisted) return;
      if (state.lastExport && state.lastExport.url) {
        try { URL.revokeObjectURL(state.lastExport.url); } catch (_) { /* 忽略 */ }
        state.lastExport = null;
      }
      if (state.sessionId && !isPlaceholderToken(state.token)) {
        const sessionId = state.sessionId;
        try {
          fetch(`/api/session/${encodeURIComponent(sessionId)}`, {
            method: 'DELETE',
            headers: { 'X-Studio-Token': state.token },
            keepalive: true,
            cache: 'no-store',
          }).catch(() => { /* 尽力清理 */ });
        } catch (_) {
          // 忽略。
        }
      }
    });

    window.addEventListener('unhandledrejection', (event) => {
      showError('general', humanizeError(event && event.reason, '发生未预期的错误，请重试。'));
    });
    window.addEventListener('error', (event) => {
      if (event && event.error) showError('general', humanizeError(event.error, '页面脚本发生错误，请刷新页面重试。'));
    });
  }

  // ---- 拖拽 ----

  function hasDraggedFiles(event) {
    const dataTransfer = event.dataTransfer;
    if (!dataTransfer) return false;
    if (dataTransfer.types) {
      for (const type of Array.from(dataTransfer.types)) {
        if (type === 'Files') return true;
      }
    }
    if (dataTransfer.items) {
      for (const item of Array.from(dataTransfer.items)) {
        if (item && item.kind === 'file') return true;
      }
    }
    return false;
  }

  function onDragEnter(event) {
    if (!hasDraggedFiles(event)) return;
    event.preventDefault();
    dragDepth += 1;
    document.body.classList.add('is-dragging');
  }

  function onDragOver(event) {
    if (!hasDraggedFiles(event)) return;
    event.preventDefault();
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = state.exporting || state.metaStatus !== 'ready' ? 'none' : 'copy';
    }
    document.body.classList.add('is-dragging');
  }

  function onDragLeave(event) {
    if (!document.body.classList.contains('is-dragging')) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0 || event.relatedTarget === null) {
      dragDepth = 0;
      document.body.classList.remove('is-dragging');
    }
  }

  function onDrop(event) {
    if (!hasDraggedFiles(event)) return;
    event.preventDefault();
    dragDepth = 0;
    document.body.classList.remove('is-dragging');
    const dataTransfer = event.dataTransfer;
    let file = null;
    if (dataTransfer && dataTransfer.files && dataTransfer.files.length) file = dataTransfer.files[0];
    if (!file) {
      const message = '未检测到文件，请重新拖入照片。';
      setUploadStatus(`上传失败：${message}`, 'error');
      showError('upload', message);
      return;
    }
    handleFile(file);
  }

  // ---- 键盘 ----

  function onGlobalKeyDown(event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    const target = event.target;
    const key = event.key;

    if (key === 'Escape') {
      if (state.holdSource) {
        event.preventDefault();
        setHoldSource(false);
        return;
      }
      if (state.error.message) {
        event.preventDefault();
        clearError();
      }
      return;
    }

    if (key === ' ' || key === 'Spacebar') {
      if (isInteractiveTarget(target)) return;
      if (!state.sourcePreview) return;
      event.preventDefault();
      if (!event.repeat) setHoldSource(true);
      return;
    }

    if (isTypingTarget(target)) return;
    if (event.shiftKey) return;
    const lower = typeof key === 'string' ? key.toLowerCase() : '';

    if ((key === '1' || key === '2' || key === '3') && state.sourcePreview) {
      event.preventDefault();
      setCompareMode(key === '1' ? 'result' : (key === '2' ? 'source' : 'split'));
      return;
    }
    if (lower === 'r' && state.sessionId) {
      event.preventDefault();
      requestManualRender();
    }
  }

  function onGlobalKeyUp(event) {
    if (event.key === ' ' || event.key === 'Spacebar') {
      if (state.holdSource) setHoldSource(false);
    }
  }

  // ------------------------------------------------------------------
  // 启动
  // ------------------------------------------------------------------

  function init() {
    cacheDom();
    state.token = readToken();
    state.exportQuality = defaultQuality();
    resetConfigToDefaults();
    bindEvents();
    refreshAll();
    void loadMeta();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
