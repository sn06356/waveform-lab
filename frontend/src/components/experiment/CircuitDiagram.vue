<template>
  <div class="circuit-diagram">
    <svg
      v-if="type === 'rc'"
      viewBox="0 0 680 300"
      class="diagram-svg"
      role="img"
      aria-label="RC 桥式正弦波振荡电路原理框图"
    >
      <defs>
        <marker id="rc-arrow" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
          <path d="M0,0 L9,4.5 L0,9 Z" fill="#64748b" />
        </marker>
        <linearGradient id="rc-amp" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#eff6ff" />
          <stop offset="100%" stop-color="#dbeafe" />
        </linearGradient>
      </defs>

      <rect x="0" y="0" width="680" height="300" rx="14" fill="#f8fafc" />
      <text x="22" y="26" class="svg-title">RC 桥式正弦波振荡电路 · 原理框图</text>

      <!-- 输出端 -->
      <line x1="430" y1="150" x2="596" y2="150" class="wire" marker-end="url(#rc-arrow)" />
      <circle cx="534" cy="150" r="4.5" fill="#2563eb" />
      <text x="566" y="136" class="node-label strong">Uo</text>
      <text x="566" y="176" class="node-label">正弦输出</text>

      <!-- 正反馈网络：输出 -> R/C -> 同相输入 -->
      <polyline points="534,150 534,45 438,45" class="wire" />
      <polyline points="192,45 158,45 158,182 296,182" class="wire" />
      <path d="M296 182 L300 180" class="wire" marker-end="url(#rc-arrow)" />
      <rect x="192" y="27" width="246" height="38" rx="9" fill="#ecfeff" stroke="#0891b2" stroke-width="1.4" />
      <text x="315" y="43" text-anchor="middle" class="box-title">RC 选频与正反馈网络</text>
      <text x="315" y="57" text-anchor="middle" class="box-sub">R = 10K / 20K / 100K（可换） · C = 0.01 µF</text>
      <circle cx="158" cy="120" r="3.5" fill="#0891b2" />
      <text x="168" y="115" class="node-label">Uf 反馈</text>

      <!-- 负反馈与稳幅 -->
      <polyline points="534,150 534,255 444,255" class="wire" />
      <polyline points="244,255 200,255 200,122 296,122" class="wire" />
      <path d="M296 122 L300 122" class="wire" marker-end="url(#rc-arrow)" />
      <rect x="244" y="236" width="200" height="38" rx="9" fill="#f0fdf4" stroke="#16a34a" stroke-width="1.4" />
      <text x="344" y="252" text-anchor="middle" class="box-title">负反馈与稳幅</text>
      <text x="344" y="266" text-anchor="middle" class="box-sub">Rf / 电位器 RW（起振调节）</text>
      <circle cx="534" cy="255" r="3.5" fill="#16a34a" />
      <circle cx="200" cy="255" r="3.5" fill="#16a34a" />
      <text x="406" y="248" class="node-label" text-anchor="start">反馈</text>

      <!-- 运放 -->
      <polygon points="300,92 300,208 432,150" fill="url(#rc-amp)" stroke="#2563eb" stroke-width="2" />
      <text x="318" y="128" class="pin-symbol">−</text>
      <text x="318" y="190" class="pin-symbol">+</text>
      <text x="368" y="155" text-anchor="middle" class="amp-label">A1</text>
      <text x="368" y="172" text-anchor="middle" class="amp-sub">集成运放</text>

      <!-- 说明 -->
      <text x="22" y="285" class="footnote">原理示意，实际接线以实验指导书图 1 为准；电源 ±12V，经 Atlas 控制。</text>
    </svg>

    <svg
      v-else
      viewBox="0 0 680 300"
      class="diagram-svg"
      role="img"
      aria-label="方波三角波发生器原理框图"
    >
      <defs>
        <marker id="st-arrow" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">
          <path d="M0,0 L9,4.5 L0,9 Z" fill="#64748b" />
        </marker>
        <linearGradient id="st-comp" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#eff6ff" />
          <stop offset="100%" stop-color="#dbeafe" />
        </linearGradient>
        <linearGradient id="st-int" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#fef3c7" />
          <stop offset="100%" stop-color="#fde68a" />
        </linearGradient>
      </defs>

      <rect x="0" y="0" width="680" height="300" rx="14" fill="#f8fafc" />
      <text x="22" y="26" class="svg-title">方波、三角波发生器 · 原理框图</text>

      <!-- A1 滞回比较器 -->
      <rect x="72" y="108" width="176" height="66" rx="12" fill="url(#st-comp)" stroke="#2563eb" stroke-width="1.6" />
      <text x="160" y="136" text-anchor="middle" class="box-title">滞回比较器 A1</text>
      <text x="160" y="154" text-anchor="middle" class="box-sub">集成运放 + 正反馈</text>

      <!-- 输出方波 -->
      <line x1="248" y1="141" x2="588" y2="141" class="wire" marker-end="url(#st-arrow)" />
      <circle cx="470" cy="141" r="4.5" fill="#2563eb" />
      <text x="560" y="126" class="node-label strong">Uo</text>
      <text x="560" y="162" class="node-label">方波 12Vpp</text>
      <text x="468" y="118" class="node-label" text-anchor="middle">f = 1000 / 2000 / 5000 Hz</text>

      <!-- 输出送积分器 -->
      <polyline points="470,141 470,224 420,224" class="wire" />
      <path d="M418 224 L414 224" class="wire" marker-end="url(#st-arrow)" />

      <!-- A2 积分器 -->
      <rect x="210" y="190" width="204" height="68" rx="12" fill="url(#st-int)" stroke="#d97706" stroke-width="1.6" />
      <text x="312" y="218" text-anchor="middle" class="box-title">积分器 A2（RC）</text>
      <text x="312" y="236" text-anchor="middle" class="box-sub">R = 10K → 5K / 2K · C</text>

      <!-- 三角波反馈回比较器 -->
      <line x1="210" y1="224" x2="72" y2="224" class="wire" marker-end="url(#st-arrow)" />
      <polyline points="72,224 40,224 40,141 72,141" class="wire" />
      <path d="M70 141 L72 141" class="wire" marker-end="url(#st-arrow)" />
      <text x="152" y="246" class="node-label" text-anchor="middle">Uo1 三角波 6Vpp</text>
      <text x="40" y="175" class="node-label" text-anchor="middle" transform="rotate(-90 40 175)">反馈</text>

      <!-- 说明 -->
      <text x="22" y="285" class="footnote">原理示意，实际接线以实验指导书图 2 为准；更换集成运放为 TL084 时须先关闭电源。</text>
    </svg>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  type: 'rc' | 'st'
}>()
</script>

<style scoped lang="less">
.circuit-diagram {
  width: 100%;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.diagram-svg {
  display: block;
  width: 100%;
  height: auto;
}

.wire {
  fill: none;
  stroke: #64748b;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.svg-title {
  font-size: 13px;
  font-weight: 700;
  fill: #0f172a;
  letter-spacing: 0.2px;
}

.box-title {
  font-size: 11px;
  font-weight: 700;
  fill: #0f172a;
}

.box-sub {
  font-size: 9.5px;
  fill: #475569;
}

.node-label {
  font-size: 10.5px;
  fill: #64748b;
}

.node-label.strong {
  font-size: 13px;
  font-weight: 800;
  fill: #1d4ed8;
}

.pin-symbol {
  font-size: 17px;
  font-weight: 700;
  fill: #1e40af;
}

.amp-label {
  font-size: 15px;
  font-weight: 800;
  fill: #1d4ed8;
}

.amp-sub {
  font-size: 9.5px;
  fill: #3b82f6;
}

.footnote {
  font-size: 9.5px;
  fill: #94a3b8;
}
</style>