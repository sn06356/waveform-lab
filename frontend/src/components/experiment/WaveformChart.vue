<template>
  <div ref="rootRef" class="waveform-chart">
    <div v-show="hasWaveform" class="chart-block">
      <div class="chart-caption">
        <span class="dot ch1"></span>
        <span>时域波形</span>
        <span class="caption-sub">{{ timeCaption }}</span>
      </div>
      <div ref="channelsRef" class="chart chart-main"></div>
    </div>
    <div v-show="hasXY" class="chart-block xy-block">
      <div class="chart-caption">
        <span class="dot xy"></span>
        <span>李萨如图形</span>
        <span class="caption-sub">{{ xyCaption }}</span>
      </div>
      <div ref="xyRef" class="chart chart-xy"></div>
    </div>
    <div v-if="!hasWaveform" class="scope-empty">
      <div class="scope-grid"></div>
      <div class="scope-empty-text">
        <div class="scope-empty-title">等待读取波形</div>
        <div>点击“读取测量数据”后，示波器波形将显示在这里</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps<{
  waveforms?: Record<string, any> | null
}>()

const rootRef = ref<HTMLDivElement | null>(null)
const channelsRef = ref<HTMLDivElement | null>(null)
const xyRef = ref<HTMLDivElement | null>(null)

let channelsChart: echarts.ECharts | null = null
let xyChart: echarts.ECharts | null = null
let resizeObserver: ResizeObserver | null = null

const palette = ['#38bdf8', '#fbbf24', '#a78bfa', '#34d399']

const hasWaveform = computed(() => Array.isArray(props.waveforms?.channels) && props.waveforms.channels.length > 0)
const hasXY = computed(() => Array.isArray(props.waveforms?.xy) && props.waveforms.xy.length > 0)
const channelList = computed<any[]>(() => (Array.isArray(props.waveforms?.channels) ? props.waveforms!.channels : []))

function channelLabel(channel: any, index: number): string {
  return channel?.label || channel?.name || `CH${index + 1}`
}

const timeCaption = computed(() => {
  const names = channelList.value.map((channel, index) => channelLabel(channel, index))
  return names.length ? `${names.join(' / ')} 随时间变化` : '各通道电压随时间变化'
})

const xyCaption = computed(() => {
  const names = channelList.value.map((channel, index) => channelLabel(channel, index))
  return `X = ${names[0] || 'X'}，Y = ${names[1] || 'Y'}`
})

function channelOption(): Record<string, any> {
  const wf = props.waveforms || {}
  const channels: any[] = Array.isArray(wf.channels) ? wf.channels : []
  const xUnit = channels[0]?.x_unit || 'ms'
  return {
    animation: false,
    backgroundColor: '#0b1220',
    legend: {
      top: 10,
      left: 14,
      icon: 'roundRect',
      itemWidth: 14,
      itemHeight: 4,
      itemGap: 18,
      textStyle: { color: '#cbd5e1', fontSize: 12 },
      data: channels.map((ch: any, index: number) => channelLabel(ch, index))
    },
    grid: { left: 62, right: 22, top: 48, bottom: 46 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15,23,42,0.96)',
      borderColor: '#334155',
      textStyle: { color: '#e2e8f0', fontSize: 12 }
    },
    xAxis: {
      type: 'value',
      name: `时间 (${xUnit})`,
      nameLocation: 'middle',
      nameGap: 28,
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      axisLine: { lineStyle: { color: '#334155' } },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } }
    },
    yAxis: {
      type: 'value',
      name: '电压 (V)',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } }
    },
    series: channels.map((ch: any, index: number) => ({
      name: channelLabel(ch, index),
      type: 'line',
      data: Array.isArray(ch.points) ? ch.points : [],
      showSymbol: false,
      smooth: false,
      clip: true,
      lineStyle: { width: 2, color: palette[index % palette.length] },
      itemStyle: { color: palette[index % palette.length] },
      emphasis: { disabled: true }
    }))
  }
}

function xyOption(): Record<string, any> {
  const wf = props.waveforms || {}
  const points: number[][] = Array.isArray(wf.xy) ? wf.xy : []
  const channels: any[] = Array.isArray(wf.channels) ? wf.channels : []
  const xLabel = channelLabel(channels[0], 0)
  const yLabel = channelLabel(channels[1], 1)
  let maxAbs = 0
  for (const point of points) {
    if (!Array.isArray(point)) continue
    const x = Math.abs(Number(point[0]))
    const y = Math.abs(Number(point[1]))
    if (Number.isFinite(x)) maxAbs = Math.max(maxAbs, x)
    if (Number.isFinite(y)) maxAbs = Math.max(maxAbs, y)
  }
  const bound = Math.max(maxAbs * 1.15, 0.1)
  return {
    animation: false,
    backgroundColor: '#0b1220',
    grid: { left: 48, right: 20, top: 28, bottom: 40 },
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(15,23,42,0.96)',
      borderColor: '#334155',
      textStyle: { color: '#e2e8f0', fontSize: 12 }
    },
    xAxis: {
      type: 'value',
      name: `${xLabel} (V)`,
      min: -bound,
      max: bound,
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      axisLine: { lineStyle: { color: '#334155' } },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } }
    },
    yAxis: {
      type: 'value',
      name: `${yLabel} (V)`,
      min: -bound,
      max: bound,
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } }
    },
    series: [
      {
        type: 'line',
        data: points,
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 2, color: '#7dd3fc' },
        itemStyle: { color: '#7dd3fc' },
        areaStyle: { color: 'rgba(56,189,248,0.06)' }
      }
    ]
  }
}

async function ensureCharts(): Promise<void> {
  if (!channelsChart && channelsRef.value) {
    channelsChart = echarts.init(channelsRef.value)
  }
  if (!xyChart && xyRef.value) {
    xyChart = echarts.init(xyRef.value)
  }
}

async function renderCharts(): Promise<void> {
  await nextTick()
  await ensureCharts()
  if (channelsChart) {
    channelsChart.setOption(channelOption(), true)
    channelsChart.resize()
  }
  if (xyChart) {
    if (hasXY.value) {
      xyChart.setOption(xyOption(), true)
      xyChart.resize()
    } else {
      xyChart.clear()
    }
  }
}

const handleResize = () => {
  channelsChart?.resize()
  xyChart?.resize()
}

onMounted(() => {
  void renderCharts()
  if (typeof ResizeObserver !== 'undefined' && rootRef.value) {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(rootRef.value)
  }
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  resizeObserver?.disconnect()
  resizeObserver = null
  channelsChart?.dispose()
  xyChart?.dispose()
  channelsChart = null
  xyChart = null
})

watch(
  () => props.waveforms,
  () => {
    void renderCharts()
  },
  { deep: true }
)
</script>

<style scoped lang="less">
.waveform-chart {
  width: 100%;
  min-width: 0;
}

.chart-block {
  margin-bottom: 12px;

  &:last-child {
    margin-bottom: 0;
  }
}

.chart-caption {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12px;
  color: #475569;
  font-weight: 600;
}

.caption-sub {
  font-weight: 400;
  color: #94a3b8;
  font-size: 11px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;

  &.ch1 {
    background: #38bdf8;
  }

  &.xy {
    background: #7dd3fc;
  }
}

.chart {
  width: 100%;
  border-radius: 12px;
  overflow: hidden;
}

.chart-main {
  height: 300px;
}

.xy-block {
  max-width: 360px;
}

.chart-xy {
  height: 280px;
}

.scope-empty {
  position: relative;
  height: 300px;
  border-radius: 12px;
  overflow: hidden;
  background:
    radial-gradient(circle at 50% 45%, rgba(56, 189, 248, 0.12), transparent 60%),
    #0b1220;
  display: flex;
  align-items: center;
  justify-content: center;
}

.scope-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.1) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.1) 1px, transparent 1px);
  background-size: 36px 36px;
}

.scope-empty-text {
  position: relative;
  text-align: center;
  color: #94a3b8;
  font-size: 12px;
  line-height: 1.8;
  padding: 0 24px;
}

.scope-empty-title {
  color: #e2e8f0;
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 4px;
}

@media (max-width: 700px) {
  .chart-main,
  .scope-empty {
    height: 230px;
  }
}
</style>
