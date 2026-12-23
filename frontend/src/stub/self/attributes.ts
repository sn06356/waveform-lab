/**
 * Attributes Store
 *
 * Generated at: 2026-12-21 20:26:06
 * SDK Version: 1.1.1
 * App Name: waveform-lab
 * App Version: 0.1.0
 * Author: RIGOL Technology
 * Description: 波形发生电路设计实验
 *
 * This file is auto-generated. Do not edit manually.
 */

import { onUnmounted } from 'vue'

import { storeManager, useAttributeMonitor } from '@rigol/uv-api'


export interface WaveformLabAttributes {
  course_id: string
  course_title: string
  current_step: string
  step_title: string
  progress_percent: number
  status: string
  quiz_passed: boolean
  current_step_passed: boolean
  last_message: string
  measurements_count: number
  power_on: boolean
  opamp: string
  latest_measurement: Record<string, any>
  step_status: any[]
  updated_at: string
}

/**
 * Create or get WaveformLabAttributes store
 *
 * @param appId - Application ID
 * @param initialState - Optional initial state
 * @returns Store manager instance
 */
export const useWaveformLab = (appId?: string, initialState?: WaveformLabAttributes) => {
  const store = storeManager.register<WaveformLabAttributes>(
    'WaveformLabAttributes',
    initialState || {
      course_id: '',
      course_title: '',
      current_step: '',
      step_title: '',
      progress_percent: 0.0,
      status: 'running',
      quiz_passed: false,
      current_step_passed: false,
      last_message: '',
      measurements_count: 0,
      power_on: false,
      opamp: '',
      latest_measurement: {},
      step_status: [],
      updated_at: '',
    },
    {}
  )

  appId = appId || 'ef1a118de02445f39fdba93acf54e27b'
  const monitor = useAttributeMonitor({
    appId: appId,
    store: store,
  })

  onUnmounted(() => {
    monitor.close()
  })

  return { store, monitor }
}
