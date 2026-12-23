<template>
  <div class="lab">
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="24" height="24" fill="none">
            <path d="M4 20c2.5-10 5.5-10 8 0s5.5 10 8 0 5.5-10 8 0" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
            <path d="M4 26h24" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity=".55" />
          </svg>
        </div>
        <div class="brand-text">
          <div class="brand-title-row">
            <h1>{{ courseTitle }}</h1>
            <span v-if="course.badge" class="badge">{{ course.badge }}</span>
          </div>
          <p>{{ course.subtitle || '课程实验平台' }}</p>
        </div>
      </div>
      <div class="topbar-actions">
        <label class="course-picker">
          <span>课程</span>
          <select :value="data?.course_id || ''" :disabled="!!busy || loading" aria-label="选择课程" @change="onCourseSelect">
            <option v-for="item in courses" :key="item.id" :value="item.id">{{ item.title }}</option>
          </select>
        </label>
        <button type="button" class="btn subtle" :disabled="!!busy || loading" @click="reloadCourses">刷新课程</button>
        <button type="button" class="btn subtle" :disabled="!!busy || loading" @click="triggerImport">导入课程</button>
        <input ref="importInput" class="hidden-input" type="file" accept=".json,application/json" @change="onImportFile" />
        <button v-if="started" type="button" class="btn danger-subtle" :disabled="!!busy" @click="performReset">重置</button>
      </div>
    </header>

    <transition name="toast">
      <div v-if="notice" class="notice" :class="notice.type">{{ notice.text }}</div>
    </transition>

    <div v-if="loading && !data" class="center-state">
      <span class="spinner"></span>
      <p>正在加载课程状态…</p>
    </div>
    <div v-else-if="!data" class="center-state">
      <div class="empty-mark">!</div>
      <p>暂时无法读取课程状态，请检查平台后端是否已启动。</p>
      <button type="button" class="btn primary" :disabled="loading" @click="loadInitial">重新加载</button>
    </div>

    <div v-else-if="!started" class="start-scroll">
      <section class="start-screen">
        <div class="start-hero">
          <div class="eyebrow">{{ start.eyebrow || 'UVAPP · 课程实验' }}</div>
          <h2>{{ start.title || courseTitle }}</h2>
          <p class="lead">{{ start.lead || course.description || '' }}</p>
          <div v-if="startFeatures.length" class="feature-grid">
            <article v-for="(feature, index) in startFeatures" :key="index" class="feature-card" :class="feature.tone || 'blue'">
              <span class="feature-icon">{{ feature.icon || '•' }}</span>
              <h3>{{ feature.title }}</h3>
              <p>{{ feature.text }}</p>
            </article>
          </div>
          <div class="start-actions">
            <button type="button" class="btn primary big" :disabled="!!busy || loading" @click="startLab">
              <span v-if="busy === 'start'" class="spinner small"></span>
              {{ start.start_button || '开始实验' }}
            </button>
            <span class="start-hint">开始后所有进度按课程分别保存；仪器通过 Atlas 发现与操作。</span>
          </div>
          <p v-if="start.note" class="start-note">{{ start.note }}</p>
        </div>
        <aside class="start-aside">
          <div class="card side-card">
            <div class="card-head">
              <div>
                <span class="kicker">课程库</span>
                <h3>加载的课程</h3>
              </div>
              <span class="pill">{{ courses.length }} 门</span>
            </div>
            <p class="muted small">课程决定步骤、理论值与判定标准。切换课程会加载该课程自己的内容和进度。</p>
            <ul class="course-list">
              <li v-for="item in courses" :key="item.id">
                <button type="button" class="course-item" :class="{ active: item.id === data?.course_id }" :disabled="!!busy" @click="chooseCourse(item.id)">
                  <span class="course-item-main">
                    <strong>{{ item.title || item.id }}</strong>
                    <small>{{ item.subtitle || item.description || item.id }}</small>
                  </span>
                  <span class="course-item-meta">
                    <span>{{ item.step_count ?? '—' }} 步</span>
                    <span v-if="item.version">v{{ item.version }}</span>
                  </span>
                </button>
              </li>
            </ul>
            <div class="course-actions">
              <button type="button" class="btn subtle small" :disabled="!!busy || loading" @click="reloadCourses">刷新课程列表</button>
              <button type="button" class="btn subtle small" :disabled="!!busy || loading" @click="triggerImport">导入 JSON 课程</button>
            </div>
            <div v-if="courseErrors.length" class="course-errors">
              <strong>部分课程文件加载失败</strong>
              <p v-for="(error, index) in courseErrors" :key="index">{{ error }}</p>
            </div>
          </div>
          <div class="card side-card framework-card">
            <div class="kicker">实验框架</div>
            <h3>课程加载软件</h3>
            <ul class="plain-list">
              <li>课程内容由 JSON 文件加载，框架保持固定</li>
              <li>Atlas 负责仪器发现、连接与测量</li>
              <li>Tron 负责答疑与报告批改；不可用时自动回退到本地规则</li>
              <li>所有动手确认项都要逐项勾选后才能继续</li>
            </ul>
          </div>
        </aside>
      </section>
    </div>

    <div v-else class="workspace">
      <aside class="sidebar">
        <div class="card side-card progress-card">
          <div class="progress-head">
            <span>学习进度</span>
            <strong>{{ progressPercent }}%</strong>
          </div>
          <div class="progress-track"><div class="progress-fill" :style="{ width: progressPercent + '%' }"></div></div>
          <p class="muted">{{ finishedCount }} / {{ gradedSteps.length }} 步已完成</p>
        </div>
        <div class="card steps-card">
          <div class="steps-card-head">
            <h3>实验步骤</h3>
            <span class="pill">{{ stepNumberText }}</span>
          </div>
          <div class="step-groups">
            <section v-for="group in stepGroups" :key="group.name" class="step-group">
              <h4>{{ group.name }}</h4>
              <ol class="step-list">
                <li
                  v-for="item in group.steps"
                  :key="item.id"
                  class="step-row"
                  :class="{ current: item.id === currentStepId, done: doneIds.has(item.id), skipped: item.kind === 'done' }"
                >
                  <span class="step-dot">{{ doneIds.has(item.id) && item.kind !== 'done' ? '✓' : stepIcon(item) }}</span>
                  <span class="step-text">
                    <strong>{{ item.short || item.title }}</strong>
                    <small v-if="item.id === currentStepId">进行中</small>
                    <small v-else-if="doneIds.has(item.id)">已完成</small>
                  </span>
                </li>
              </ol>
            </section>
          </div>
        </div>
      </aside>

      <main ref="mainScrollRef" class="main-scroll">
        <div class="step-banner">
          <div class="step-banner-main">
            <span class="banner-kicker">步骤 {{ stepNumberText }} · {{ kindLabel(currentStep.kind) }}</span>
            <h2>{{ currentStep.title }}</h2>
            <p v-if="currentStep.description">{{ currentStep.description }}</p>
          </div>
          <span class="kind-chip" :class="currentStep.kind">{{ kindLabel(currentStep.kind) }}</span>
        </div>

        <section v-if="stepKind === 'intro'" class="step-content">
          <div v-if="microcourseEnabled" class="card micro-card">
            <div class="card-head">
              <div>
                <span class="kicker">微课</span>
                <h3>{{ microcourse.title || '仪器使用微课' }}</h3>
              </div>
              <span class="duration-pill">约 {{ formatDuration(totalDuration) }}</span>
            </div>
            <p v-if="microcourse.summary" class="muted">{{ microcourse.summary }}</p>
            <div class="player">
              <div class="player-top">
                <span class="rec-dot"></span>
                <span class="player-title">{{ activeChapter?.title || microcourse.title }}</span>
                <span class="player-time">{{ clock(elapsed) }} / {{ clock(totalDuration) }}</span>
              </div>
              <div class="chapter-tabs">
                <button
                  v-for="(chapter, index) in chapters"
                  :key="index"
                  type="button"
                  class="chapter-pill"
                  :class="{ active: activeChapterIndex === index, seen: index < activeChapterIndex }"
                  @click="jumpChapter(index)"
                >
                  {{ index + 1 }}. {{ chapter.title }}
                </button>
              </div>
              <div class="chapter-body">
                <div class="wave-bars" aria-hidden="true">
                  <span v-for="n in 26" :key="n" :style="{ animationDelay: n * 0.07 + 's', height: 12 + ((n * 17) % 34) + 'px' }"></span>
                </div>
                <p>{{ activeChapter?.content || '' }}</p>
              </div>
              <div class="player-progress"><div :style="{ width: microProgress + '%' }"></div></div>
              <div class="player-controls">
                <button type="button" class="icon-btn" :disabled="totalDuration <= 0" @click="togglePlay">{{ playerPlaying ? '⏸' : '▶' }}</button>
                <button type="button" class="icon-btn" :disabled="totalDuration <= 0" title="快进" @click="fastForward">⏩</button>
                <span class="muted small">{{ playerPlaying ? '正在播放微课' : elapsed >= totalDuration && totalDuration > 0 ? '微课已播放完毕' : '点击播放，可快进或跳转章节' }}</span>
              </div>
              <label class="check-row micro-check" :class="{ checked: microcourseWatched }">
                <input type="checkbox" :checked="microcourseWatched" :disabled="!!busy" @change="onMicroChange" />
                <span class="check-text"><strong>{{ currentStep.microcourse_label || '我已观看并确认完成本节仪器使用微课' }}</strong></span>
              </label>
            </div>
          </div>

          <div v-if="showQuiz" class="card quiz-card">
            <div class="card-head">
              <div>
                <span class="kicker">预习题</span>
                <h3>课前自测</h3>
              </div>
              <span class="pill">共 {{ quizQuestions.length }} 题 · 通过线 {{ quizPassPercent }}%</span>
            </div>
            <p class="muted">提交前请先勾选确认完成微课。正确率达标后自动进入下一步；未达标可查看讲解后重新作答。</p>
            <div class="quiz-list">
              <article v-for="(question, qi) in quizQuestions" :key="question.id || qi" class="quiz-item">
                <div class="quiz-title">
                  <span class="quiz-index">{{ qi + 1 }}</span>
                  <div>
                    <strong>{{ question.question }}</strong>
                    <small v-if="question.topic">{{ question.topic }}</small>
                  </div>
                </div>
                <div class="options">
                  <button
                    v-for="(option, oi) in question.options"
                    :key="oi"
                    type="button"
                    class="option"
                    :class="{
                      selected: quizAnswers[qi] === oi,
                      correct: quizResult && !quizResult.passed && correctIndexFor(qi) === oi,
                      wrong: quizResult && !quizResult.passed && quizAnswers[qi] === oi && correctIndexFor(qi) !== null && correctIndexFor(qi) !== oi,
                    }"
                    :disabled="!!busy || Boolean(quizResult && quizResult.passed)"
                    @click="chooseQuizOption(Number(qi), Number(oi))"
                  >
                    <span class="option-letter">{{ String.fromCharCode(65 + Number(oi)) }}</span>
                    <span>{{ option }}</span>
                  </button>
                </div>
              </article>
            </div>
            <div v-if="quizResult" class="quiz-result" :class="quizResult.passed ? 'ok' : 'bad'">
              <div class="quiz-result-head">
                <strong>{{ quizResult.passed ? '预习题通过' : '预习题未通过' }}</strong>
                <span>答对 {{ quizResult.correct }} / {{ quizResult.total }} 题（{{ quizResult.percent }}%）</span>
              </div>
              <p v-if="quizResult.passed">正确率达到 {{ quizResult.pass_percent ?? quizPassPercent }}%，已进入下一步。</p>
              <template v-else>
                <p>正确率需达到 {{ quizResult.pass_percent ?? quizPassPercent }}% 才能进入下一步，请复习后重新作答。</p>
                <div v-if="quizResult.wrong_questions?.length" class="wrong-list">
                  <div v-for="(wrong, wi) in quizResult.wrong_questions" :key="wi" class="wrong-item">
                    <strong>{{ wrong.topic || `第 ${Number(wi) + 1} 题` }}</strong>
                    <p>你的选择：{{ wrong.selected_text || '未作答' }}<br />正确答案：{{ wrong.correct_text || '—' }}</p>
                    <p v-if="wrong.explanation" class="muted">{{ wrong.explanation }}</p>
                    <p v-if="wrong.knowledge" class="knowledge">知识点：{{ wrong.knowledge }}</p>
                  </div>
                </div>
                <div v-if="quizResult.explanation" class="ai-explain">
                  <span class="ai-tag">{{ quizResult.explanation_source === 'tron' ? 'Tron 讲解' : '学习提示' }}</span>
                  <p>{{ quizResult.explanation }}</p>
                </div>
              </template>
            </div>
            <div class="quiz-footer">
              <span class="muted small">已作答 {{ quizAnsweredCount }} / {{ quizQuestions.length }}</span>
              <div class="quiz-actions">
                <button type="button" class="btn subtle" :disabled="!!busy" @click="resetQuiz">清空重答</button>
                <button type="button" class="btn primary" :disabled="!!busy || !canSubmitQuiz" @click="submitQuiz">提交预习题</button>
              </div>
            </div>
            <p v-if="microcourseEnabled && !microcourseWatched" class="hint-line">请先勾选上方微课确认项，再提交预习题。</p>
          </div>
        </section>

        <section v-else-if="stepKind === 'checklist'" class="step-content">
          <div class="card checklist-card">
            <div class="card-head">
              <div>
                <span class="kicker">动手确认</span>
                <h3>{{ currentStep.check_title || currentStep.title }}</h3>
              </div>
              <span class="pill" :class="{ done: allChecksDone }">{{ checksProgress.done }} / {{ checksProgress.total }} 已确认</span>
            </div>
            <p class="muted">{{ currentStep.check_description || '请逐项完成以下操作并勾选确认。全部必确认项勾选后才能进入下一步。' }}</p>

            <div v-if="currentStep.layout === 'equipment'" class="equipment-grid">
              <label v-for="item in checklistItems" :key="item.id" class="check-card" :class="{ checked: isChecked(item.id), disabled: checkDisabled(item) }">
                <input type="checkbox" :checked="isChecked(item.id)" :disabled="checkDisabled(item)" @change="onCheckChange($event, item.id)" />
                <span class="check-card-body">
                  <span class="check-icon">{{ item.icon || '•' }}</span>
                  <strong>{{ item.label }}</strong>
                  <small v-if="item.description">{{ item.description }}</small>
                </span>
                <span v-if="item.required !== false" class="required-tag">必确认</span>
              </label>
            </div>
            <div v-else class="wire-layout" :class="{ plain: currentStep.layout !== 'wire' }">
              <div v-if="currentStep.diagram" class="wire-diagram">
                <CircuitDiagram :type="currentStep.diagram" />
              </div>
              <div class="wire-checks">
                <label v-for="item in checklistItems" :key="item.id" class="check-row" :class="{ checked: isChecked(item.id), disabled: checkDisabled(item) }">
                  <input type="checkbox" :checked="isChecked(item.id)" :disabled="checkDisabled(item)" @change="onCheckChange($event, item.id)" />
                  <span class="check-text">
                    <strong>{{ item.label }}</strong>
                    <small v-if="item.description">{{ item.description }}</small>
                  </span>
                </label>
              </div>
            </div>
            <div v-if="currentStep.callout" class="callout">{{ currentStep.callout }}</div>
            <div class="checklist-footer">
              <span class="muted small">{{ allChecksDone ? '所有必确认项已勾选，可以进入下一步。' : '请完成并勾选所有必确认项后再继续。' }}</span>
              <button type="button" class="btn primary" :disabled="!!busy || !allChecksDone" @click="completeChecklist">
                {{ currentStep.next_label || '确认完成，进入下一步' }}
              </button>
            </div>
          </div>
        </section>

        <section v-else-if="stepKind === 'measure'" class="step-content">
          <div v-if="measurement.power_required || replaceConfig" class="card power-card">
            <div class="card-head">
              <div>
                <span class="kicker">实验电源</span>
                <h3>{{ power.label || '实验电源' }}</h3>
              </div>
              <span class="power-state" :class="{ on: state.power_on }">{{ powerStateText }}</span>
            </div>
            <p class="muted">{{ measurement.power_required ? `本步骤需要先接通 ${power.label || '实验电源'}（±${powerVoltage}V）。` : '更换器件前请先关闭电源；关闭电源并完成更换后再重新接通。' }}</p>
            <div class="power-row">
              <button type="button" class="btn" :class="state.power_on ? 'danger-subtle' : 'primary'" :disabled="!!busy" @click="togglePower">{{ powerButtonText }}</button>
              <span class="muted small">{{ state.power_on ? '电源已接通，请按实验要求完成测量。' : '电源已关闭。' }}</span>
            </div>
          </div>

          <div v-if="extraCourseActions.length" class="card actions-card">
            <div class="card-head">
              <div>
                <span class="kicker">课程操作</span>
                <h3>仪器操作</h3>
              </div>
            </div>
            <div class="action-list">
              <div v-for="action in extraCourseActions" :key="action.id" class="action-item">
                <div>
                  <strong>{{ action.label || action.id }}</strong>
                  <p v-if="action.description" class="muted small">{{ action.description }}</p>
                </div>
                <button type="button" class="btn" :disabled="!!busy" @click="runCourseAction(action)">执行</button>
              </div>
            </div>
          </div>

          <div v-if="replaceConfig" class="card replace-card">
            <div class="card-head">
              <div>
                <span class="kicker">更换器件</span>
                <h3>{{ replaceConfig.title || '更换器件' }}</h3>
              </div>
              <span class="replace-target">{{ replaceConfig.label || replaceConfig.key }} → {{ replaceConfig.target }}</span>
            </div>
            <p>{{ replaceConfig.instruction }}</p>
            <p v-if="replaceConfig.power_off_required" class="muted small">更换前必须关闭电源；关闭电源并勾选对应确认项后，系统会记录更换结果。</p>
            <p class="replace-status">当前器件状态：<strong>{{ componentSummary }}</strong></p>
          </div>

          <div class="card measure-card">
            <div class="card-head">
              <div>
                <span class="kicker">测量记录</span>
                <h3>{{ measurement.measure_title || currentStep.title }}</h3>
              </div>
              <span class="pill" :class="{ done: Boolean(reading) }">{{ reading ? sourceLabel(reading.source) : '待读取' }}</span>
            </div>
            <p v-if="measurement.guide" class="muted">{{ measurement.guide }}</p>
            <div v-if="measurement.setup_hint" class="callout subtle">{{ measurement.setup_hint }}</div>

            <div v-if="optionSet" class="option-section">
              <div class="section-label">
                <span>{{ optionSet.label || '试验条件' }}</span>
                <span v-if="optionSet.require_all" class="muted small">需完成全部选项</span>
              </div>
              <div class="option-pills">
                <button
                  v-for="option in optionOptions"
                  :key="option.value"
                  type="button"
                  class="option-pill"
                  :class="{ active: selectedOptionValue === String(option.value), passed: isOptionPassed(String(option.value)) }"
                  :disabled="!!busy"
                  @click="chooseOption(String(option.value))"
                >
                  <span>{{ option.label || option.value }}</span>
                  <small v-if="option.description">{{ option.description }}</small>
                  <span v-if="isOptionPassed(String(option.value))" class="pill-check">✓</span>
                </button>
              </div>
            </div>

            <div v-if="manualChecks.length" class="manual-checks">
              <div class="section-label">
                <span>动手确认</span>
                <span class="muted small">{{ checksProgress.done }} / {{ checksProgress.total }} 已确认</span>
              </div>
              <label v-for="item in manualChecks" :key="item.id" class="check-row" :class="{ checked: isChecked(item.id), disabled: checkDisabled(item) }">
                <input type="checkbox" :checked="isChecked(item.id)" :disabled="checkDisabled(item)" @change="onCheckChange($event, item.id)" />
                <span class="check-text">
                  <strong>{{ item.label }}</strong>
                  <small v-if="item.description">{{ item.description }}</small>
                </span>
              </label>
              <p v-if="replaceConfig && replaceConfig.power_off_required && state.power_on" class="hint-line">更换器件确认项需要先关闭电源后才能勾选。</p>
            </div>

            <div class="theory-box">
              <div class="section-label">
                <span>课程固定理论值与标准</span>
                <span class="pill">容差 ±{{ tolerance }}%</span>
              </div>
              <div v-if="constants.length || formulas.length" class="theory-foundation">
                <div v-if="constants.length" class="theory-grid">
                  <div v-for="constant in constants" :key="constant.key" class="theory-item">
                    <small>{{ constant.label }}</small>
                    <strong>{{ formatNumber(constant.value, constant.digits ?? 2) }} {{ constant.unit }}</strong>
                  </div>
                </div>
                <div v-if="formulas.length" class="formula-list">
                  <div v-for="formula in formulas" :key="formula.id" class="formula-row">
                    <span class="formula-label">{{ formula.label }}</span>
                    <code>{{ formula.expression }}</code>
                    <small v-if="formula.note">{{ formula.note }}</small>
                  </div>
                </div>
              </div>
              <div class="section-label sub"><span>本步骤理论值</span></div>
              <div class="theory-grid">
                <div v-for="row in theoryRows" :key="row.key" class="theory-item">
                  <small>{{ row.label }}</small>
                  <strong>{{ fmtTheoryRow(row) }}</strong>
                </div>
              </div>
              <p v-if="!measurement.skip_tolerance" class="muted small">判定标准：相对偏差不超过 ±{{ tolerance }}% 视为通过。</p>
              <p v-else class="muted small">本步骤按课程要求仅记录数据，不设容差门槛。</p>
            </div>

            <div class="measure-buttons">
              <button type="button" class="btn primary" :disabled="!!busy || !canRead" @click="readData">
                <span v-if="busy === 'read'" class="spinner small"></span>
                {{ reading ? '重新读取数据' : '读取测量数据' }}
              </button>
              <span v-if="!allChecksDone" class="hint-line">请先勾选完成所有必确认项。</span>
              <span v-else-if="measurement.power_required && !state.power_on" class="hint-line">请先接通电源。</span>
              <span v-else-if="!componentsReady" class="hint-line">请先完成器件更换。</span>
            </div>

            <div v-if="reading" class="reading-panel">
              <div class="reading-head">
                <div>
                  <strong>测量读数</strong>
                  <small v-if="reading.note">{{ reading.note }}</small>
                </div>
                <span class="source-chip" :class="reading.source">{{ sourceLabel(reading.source) }}</span>
              </div>
              <div class="field-grid">
                <div v-for="field in fields" :key="field.key" class="field-item">
                  <label :for="`field-${field.key}`">{{ field.label }} <span v-if="field.unit">({{ field.unit }})</span></label>
                  <input
                    v-if="!field.computed"
                    :id="`field-${field.key}`"
                    class="input"
                    type="number"
                    step="any"
                    :value="formValues[field.key] ?? ''"
                    :disabled="!!busy"
                    @input="onFieldInput(field.key, $event)"
                  />
                  <div v-else class="computed-value">{{ formatNumber(formPreview[field.key], Number(field.digits ?? 2)) }} <small>{{ field.unit }}</small></div>
                  <small v-if="field.help" class="muted">{{ field.help }}</small>
                </div>
              </div>
              <label class="note-field">
                <span>备注（可选）</span>
                <input v-model="measureNote" class="input" type="text" placeholder="可记录仪表量程、观察到的现象等" :disabled="!!busy" />
              </label>
              <div class="measure-buttons">
                <button type="button" class="btn primary" :disabled="!!busy || !reading" @click="submitData">提交测量结果</button>
                <span class="muted small">修改读数后点击提交，后端会按课程容差重新判定。</span>
              </div>
            </div>

            <div v-if="reading && hasWaveformData(reading.waveforms)" class="wave-section">
              <div class="section-label">
                <span>{{ measurement.waveform?.title || '测量波形' }}</span>
                <span class="source-chip" :class="reading.waveform_source">{{ waveformSourceLabel(reading.waveform_source) }}</span>
              </div>
              <p v-if="measurement.waveform?.description" class="muted small">{{ measurement.waveform.description }}</p>
              <WaveformChart :waveforms="reading.waveforms" />
            </div>

            <div v-if="lastSubmit" class="submit-result" :class="lastSubmit.passed ? 'ok' : 'bad'">
              <div class="result-head">
                <strong>{{ resultTitle }}</strong>
                <span v-if="resultOptionLabel" class="pill">{{ resultOptionLabel }}</span>
              </div>
              <p v-if="lastSubmit.message">{{ lastSubmit.message }}</p>
              <div v-if="!lastSubmit.passed && lastSubmit.diagnostics?.length" class="diagnostics">
                <strong>排查建议</strong>
                <ul>
                  <li v-for="(tip, index) in lastSubmit.diagnostics" :key="index">{{ tip }}</li>
                </ul>
              </div>
              <div v-if="resultRows.length" class="table-wrap">
                <table class="result-table">
                  <thead>
                    <tr><th>测量项</th><th>测量值</th><th>理论值</th><th>偏差</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in resultRows" :key="row.key">
                      <td>{{ row.label }}</td>
                      <td>{{ row.value }}</td>
                      <td>{{ row.theory }}</td>
                      <td :class="deviationClass(row.deviation)">{{ row.deviationText }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div v-if="recordRows.length" class="card records-card">
            <div class="card-head">
              <div>
                <span class="kicker">实验记录</span>
                <h3>已通过的数据</h3>
              </div>
              <span class="pill">{{ recordRows.length }} 条</span>
            </div>
            <div class="table-scroll">
              <table class="records-table">
                <thead>
                  <tr><th>步骤</th><th>条件</th><th>测量值</th><th>理论值</th><th>偏差</th><th>来源</th></tr>
                </thead>
                <tbody>
                  <tr v-for="row in recordRows" :key="row.id">
                    <td><strong>{{ row.stepTitle }}</strong><small v-if="row.measureTitle">{{ row.measureTitle }}</small></td>
                    <td>{{ row.option || '—' }}</td>
                    <td>{{ row.valuesText }}</td>
                    <td>{{ row.theoryText }}</td>
                    <td :class="row.hasWarning ? 'bad' : row.skipped ? 'neutral' : 'ok'">{{ row.deviationText }}</td>
                    <td><span class="source-chip" :class="row.sourceKey">{{ row.source }}</span><small v-if="row.waveformSource">{{ row.waveformSource }}</small></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-else-if="stepKind === 'report'" class="step-content">
          <div class="card report-card">
            <div class="card-head">
              <div>
                <span class="kicker">实验报告</span>
                <h3>{{ reportConfig.card_title || currentStep.title }}</h3>
              </div>
              <span class="pill">需批改通过</span>
            </div>
            <p v-if="reportConfig.description" class="muted">{{ reportConfig.description }}</p>
            <p v-if="reportConfig.toolbar_hint" class="callout subtle small">{{ reportConfig.toolbar_hint }}</p>
            <div class="report-editor-wrap">
              <textarea
                v-model="reportContent"
                class="report-editor"
                :placeholder="reportConfig.conclusion_placeholder || '请撰写实验报告…'"
                :disabled="!!busy"
                @input="reportTouched = true"
              ></textarea>
              <div class="report-meta">
                <span>{{ reportContent.length }} 字符</span>
                <span v-if="reportTouched">已手动编辑</span>
                <span v-else>以下内容来自课程草稿，可自行编辑</span>
              </div>
            </div>
            <div class="report-actions">
              <button type="button" class="btn subtle" :disabled="!!busy || reportLoading" @click="fetchDraft(true)">
                {{ reportLoading ? '载入中…' : '载入课程草稿' }}
              </button>
              <button type="button" class="btn primary" :disabled="!!busy || reportLoading || !reportContent.trim()" @click="submitReport">
                <span v-if="busy === 'report'" class="spinner small"></span>
                {{ busy === 'report' ? '批改中…' : '提交报告并批改' }}
              </button>
            </div>
            <div v-if="reportState" class="grade-panel" :class="reportState.status === 'pass' ? 'ok' : 'bad'">
              <div class="grade-head">
                <div>
                  <strong>{{ reportState.status === 'pass' ? '报告已通过' : '报告需要补全' }}</strong>
                  <small>第 {{ reportState.round ?? 1 }} 次提交 · {{ gradingSourceLabel(reportState.source) }}</small>
                </div>
                <span v-if="reportState.score !== undefined && reportState.score !== null" class="grade-score">{{ reportState.score }}<small>分</small></span>
              </div>
              <p v-if="reportState.summary">{{ reportState.summary }}</p>
              <div v-if="reportState.missing?.length" class="grade-list missing">
                <strong>缺失内容</strong>
                <ul>
                  <li v-for="(item, index) in reportState.missing" :key="index">{{ item }}</li>
                </ul>
              </div>
              <div v-if="reportState.comments?.length" class="grade-list">
                <strong>批注</strong>
                <ul>
                  <li v-for="(item, index) in reportState.comments" :key="index">{{ item }}</li>
                </ul>
              </div>
            </div>
          </div>

          <div v-if="recordRows.length" class="card records-card">
            <div class="card-head">
              <div>
                <span class="kicker">实验记录</span>
                <h3>已通过的数据</h3>
              </div>
              <span class="pill">{{ recordRows.length }} 条</span>
            </div>
            <div class="table-scroll">
              <table class="records-table">
                <thead>
                  <tr><th>步骤</th><th>条件</th><th>测量值</th><th>理论值</th><th>偏差</th><th>来源</th></tr>
                </thead>
                <tbody>
                  <tr v-for="row in recordRows" :key="row.id">
                    <td><strong>{{ row.stepTitle }}</strong><small v-if="row.measureTitle">{{ row.measureTitle }}</small></td>
                    <td>{{ row.option || '—' }}</td>
                    <td>{{ row.valuesText }}</td>
                    <td>{{ row.theoryText }}</td>
                    <td :class="row.hasWarning ? 'bad' : row.skipped ? 'neutral' : 'ok'">{{ row.deviationText }}</td>
                    <td><span class="source-chip" :class="row.sourceKey">{{ row.source }}</span><small v-if="row.waveformSource">{{ row.waveformSource }}</small></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-else-if="stepKind === 'done'" class="step-content">
          <div class="card done-card">
            <div class="done-burst">✓</div>
            <span class="kicker">{{ courseTitle }}</span>
            <h2>实验完成</h2>
            <p class="muted">{{ doneMessage }}</p>
            <div class="done-stats">
              <div><strong>{{ recordRows.length }}</strong><span>测量记录</span></div>
              <div><strong>{{ reportState?.score ?? '—' }}</strong><span>报告得分</span></div>
              <div><strong>{{ quizPercent }}</strong><span>预习题正确率</span></div>
            </div>
            <div class="done-actions">
              <button type="button" class="btn primary" :disabled="!!busy" @click="restart">重新开始实验</button>
              <button type="button" class="btn subtle" :disabled="!!busy" @click="downloadReport">导出实验报告</button>
              <button type="button" class="btn subtle" :disabled="!!busy" @click="performReset">返回课程首页</button>
            </div>
          </div>
          <div v-if="recordRows.length" class="card records-card">
            <div class="card-head">
              <div>
                <span class="kicker">实验记录</span>
                <h3>完成数据汇总</h3>
              </div>
              <span class="pill">{{ recordRows.length }} 条</span>
            </div>
            <div class="table-scroll">
              <table class="records-table">
                <thead>
                  <tr><th>步骤</th><th>条件</th><th>测量值</th><th>理论值</th><th>偏差</th><th>来源</th></tr>
                </thead>
                <tbody>
                  <tr v-for="row in recordRows" :key="row.id">
                    <td><strong>{{ row.stepTitle }}</strong><small v-if="row.measureTitle">{{ row.measureTitle }}</small></td>
                    <td>{{ row.option || '—' }}</td>
                    <td>{{ row.valuesText }}</td>
                    <td>{{ row.theoryText }}</td>
                    <td :class="row.hasWarning ? 'bad' : row.skipped ? 'neutral' : 'ok'">{{ row.deviationText }}</td>
                    <td><span class="source-chip" :class="row.sourceKey">{{ row.source }}</span><small v-if="row.waveformSource">{{ row.waveformSource }}</small></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-else class="step-content">
          <div class="card"><p class="muted">未知步骤类型：{{ stepKind }}</p></div>
        </section>
      </main>

      <aside class="rightbar">
        <section class="card instruments-card">
          <div class="card-head">
            <div>
              <span class="kicker">Atlas</span>
              <h3>仪器管理</h3>
            </div>
            <button type="button" class="icon-btn" :disabled="instrumentsLoading" title="刷新仪器" @click="refreshInstruments">⟳</button>
          </div>
          <div v-if="instrumentSummary" class="summary-row">
            <span>总数 {{ instrumentSummary.total_instruments ?? instruments.length }}</span>
            <span class="summary-online">在线 {{ instrumentSummary.online_instruments ?? 0 }}</span>
            <span>离线 {{ instrumentSummary.offline_instruments ?? 0 }}</span>
          </div>
          <div v-if="instrumentError" class="inline-alert">{{ instrumentError }}</div>
          <div v-else-if="instrumentsLoading && !instruments.length" class="muted small">正在通过 Atlas 读取仪器…</div>
          <div v-else-if="!instruments.length" class="muted small">暂无已注册仪器。需要先在 Atlas 中注册并连接仪器。</div>
          <ul v-else class="instrument-list">
            <li v-for="instrument in instruments" :key="instrument.key" class="instrument-item">
              <div class="instrument-main">
                <strong>{{ instrument.label || instrument.model || instrument.key }}</strong>
                <small>{{ instrument.manufacturer || '' }} {{ instrument.model || '' }} · {{ instrument.instrumentType || instrument.instrument_type || '仪器' }}</small>
                <code>{{ instrument.key }}</code>
              </div>
              <div class="instrument-actions">
                <span class="conn" :class="connectionClass(instrument)">{{ connectionLabel(instrument) }}</span>
                <button type="button" class="btn tiny" :disabled="!!busy" @click="testInstrument(instrument.key)">测试</button>
              </div>
            </li>
          </ul>
          <p class="muted tiny">所有仪器读取与操作都通过 Atlas Action 完成；仪器离线时返回明确错误，不会伪造数据。</p>
        </section>

        <section class="card chat-card">
          <div class="card-head">
            <div>
              <span class="kicker">Tron</span>
              <h3>AI 助教</h3>
            </div>
            <span class="pill">课程答疑</span>
          </div>
          <div ref="chatListRef" class="chat-list">
            <div v-if="!chatLog.length" class="chat-empty">
              <span class="chat-avatar">T</span>
              <p>{{ assistant.empty_text || '有任何关于本课程的问题，可以在这里提问。' }}</p>
            </div>
            <div v-for="(message, index) in chatLog" :key="index" class="chat-row" :class="message.role === 'user' ? 'user' : 'assistant'">
              <span v-if="message.role !== 'user'" class="chat-avatar small">T</span>
              <div class="bubble">
                <p>{{ message.text }}</p>
                <small v-if="message.role !== 'user'">{{ sourceLabel(message.source) }}</small>
              </div>
            </div>
            <div v-if="chatLoading" class="chat-row assistant">
              <span class="chat-avatar small">T</span>
              <div class="bubble typing"><span></span><span></span><span></span></div>
            </div>
          </div>
          <div v-if="quickPrompts.length" class="quick-prompts">
            <button v-for="(prompt, index) in quickPrompts" :key="index" type="button" class="quick-prompt" :disabled="chatLoading || !!busy" @click="sendChat(prompt)">{{ prompt }}</button>
          </div>
          <form class="chat-form" @submit.prevent="sendChat()">
            <input v-model="chatInput" class="chat-input" type="text" :placeholder="assistant.input_placeholder || '输入你的问题…'" :disabled="chatLoading || !!busy" />
            <button type="submit" class="btn primary small" :disabled="chatLoading || !!busy || !chatInput.trim()">发送</button>
          </form>
        </section>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { Client } from '@/stub/self/actions'
import WaveformChart from '@/components/experiment/WaveformChart.vue'
import CircuitDiagram from '@/components/experiment/CircuitDiagram.vue'

type Payload = Record<string, any>
type NoticeType = 'success' | 'error' | 'info'

const client = new Client()
const data = ref<Payload | null>(null)
const loading = ref(true)
const busy = ref('')
const notice = ref<{ text: string; type: NoticeType } | null>(null)
const selectedOptions = ref<Record<string, string>>({})
const reading = ref<Payload | null>(null)
const formValues = ref<Record<string, string | number>>({})
const measureNote = ref('')
const lastSubmit = ref<Payload | null>(null)
const quizAnswers = ref<Array<number | null>>([])
const quizResult = ref<Payload | null>(null)
const reportContent = ref('')
const reportTouched = ref(false)
const reportLoading = ref(false)
const elapsed = ref(0)
const playerPlaying = ref(false)
const instruments = ref<Payload[]>([])
const instrumentSummary = ref<Payload | null>(null)
const instrumentError = ref('')
const instrumentsLoading = ref(false)
const chatInput = ref('')
const chatLoading = ref(false)
const chatListRef = ref<HTMLDivElement | null>(null)
const mainScrollRef = ref<HTMLDivElement | null>(null)
const importInput = ref<HTMLInputElement | null>(null)

let playTimer: ReturnType<typeof setInterval> | null = null
let noticeTimer: ReturnType<typeof setTimeout> | null = null

const course = computed<Payload>(() => data.value?.course ?? {})
const courseTitle = computed(() => String(course.value.title || data.value?.course_id || '课程实验'))
const state = computed<Payload>(() => data.value?.state ?? {})
const started = computed(() => Boolean(state.value.started))
const steps = computed<Payload[]>(() => (Array.isArray(data.value?.steps) ? data.value!.steps : []))
const courses = computed<Payload[]>(() => (Array.isArray(data.value?.courses) ? data.value!.courses : []))
const courseErrors = computed<string[]>(() => (Array.isArray(data.value?.course_errors) ? data.value!.course_errors.map((item: unknown) => String(item)) : []))
const start = computed<Payload>(() => data.value?.start ?? {})
const startFeatures = computed<Payload[]>(() => (Array.isArray(start.value.features) ? start.value.features : []))
const theory = computed<Payload>(() => data.value?.theory ?? {})
const constants = computed<Payload[]>(() => (Array.isArray(theory.value.constants) ? theory.value.constants : []))
const formulas = computed<Payload[]>(() => (Array.isArray(theory.value.formulas) ? theory.value.formulas : []))
const quiz = computed<Payload>(() => data.value?.quiz ?? {})
const quizQuestions = computed<Payload[]>(() => (Array.isArray(quiz.value.questions) ? quiz.value.questions : []))
const quizPassPercent = computed(() => Number(quiz.value.pass_percent ?? 80))
const microcourse = computed<Payload>(() => data.value?.microcourse ?? {})
const chapters = computed<Payload[]>(() => (Array.isArray(microcourse.value.chapters) ? microcourse.value.chapters : []))
const totalDuration = computed(() => Math.max(0, Number(microcourse.value.duration_seconds ?? 0)))
const reportConfig = computed<Payload>(() => data.value?.report ?? {})
const assistant = computed<Payload>(() => data.value?.assistant ?? {})
const power = computed<Payload>(() => data.value?.power ?? {})
const powerVoltage = computed(() => {
  const value = Number(power.value.voltage ?? 12)
  return Number.isFinite(value) ? value : 12
})
const extraCourseActions = computed<Payload[]>(() => {
  const actions = course.value.actions
  if (!actions || typeof actions !== 'object') return []
  const powerActions = new Set<string>([
    String(power.value.on_action || ''),
    String(power.value.off_action || ''),
  ])
  return Object.entries(actions as Record<string, Payload>)
    .filter(([id, config]) => Boolean(config) && typeof config === 'object' && !powerActions.has(id))
    .map(([id, config]) => ({ id, ...config }))
})
const tolerance = computed<number>(() => {
  const value = Number(data.value?.tolerance_percent ?? theory.value.tolerance_percent ?? 10)
  return Number.isFinite(value) ? value : 10
})
const records = computed<Payload[]>(() => (Array.isArray(state.value.records) ? state.value.records : []))
const currentStepId = computed<string>(() => String(state.value.current_step || steps.value[0]?.id || ''))
const currentStep = computed<Payload>(() => steps.value.find((item) => item.id === currentStepId.value) ?? {})
const stepKind = computed(() => String(currentStep.value.kind || ''))
const stepIndex = computed(() => steps.value.findIndex((item) => item.id === currentStepId.value))
const stepNumberText = computed(() => `${Math.min(stepIndex.value + 1, steps.value.length)} / ${steps.value.length}`)
const measurement = computed<Payload>(() => currentStep.value.measurement ?? {})
const fields = computed<Payload[]>(() => (Array.isArray(measurement.value.fields) ? measurement.value.fields : []))
const optionSet = computed<Payload | null>(() => (measurement.value.option_set ? measurement.value.option_set : null))
const optionOptions = computed<Payload[]>(() => (Array.isArray(optionSet.value?.options) ? optionSet.value!.options : []))
const manualChecks = computed<Payload[]>(() => (Array.isArray(measurement.value.manual_checks) ? measurement.value.manual_checks : []))
const checklistItems = computed<Payload[]>(() => (Array.isArray(currentStep.value.items) ? currentStep.value.items : []))
const replaceConfig = computed<Payload | null>(() => (measurement.value.replace_component ? measurement.value.replace_component : null))
const activeCheckItems = computed<Payload[]>(() => (stepKind.value === 'checklist' ? checklistItems.value : stepKind.value === 'measure' ? manualChecks.value : []))
const doneIds = computed<Set<string>>(() => {
  const raw = Array.isArray(state.value.completed_steps) ? state.value.completed_steps : []
  return new Set<string>(raw.map((item: unknown) => String(item)))
})
const gradedSteps = computed<Payload[]>(() => steps.value.filter((item) => item.kind !== 'done'))
const finishedCount = computed(() => gradedSteps.value.filter((item) => doneIds.value.has(String(item.id))).length)
const progressPercent = computed(() => Math.round((finishedCount.value / Math.max(1, gradedSteps.value.length)) * 100))
const microcourseWatched = computed(() => Boolean(state.value.microcourse_watched))
const microcourseEnabled = computed(() => stepKind.value === 'intro' && currentStep.value.microcourse !== false)
const canSubmitQuiz = computed(() => !microcourseEnabled.value || microcourseWatched.value)
const showQuiz = computed(() => stepKind.value === 'intro' && currentStep.value.quiz !== false && quizQuestions.value.length > 0)
const quizAnsweredCount = computed(() => quizAnswers.value.filter((value) => value !== null && value !== undefined).length)
const activeChapterIndex = computed(() => {
  const items = chapters.value
  if (!items.length) return 0
  const total = totalDuration.value
  if (total <= 0) return 0
  return Math.min(items.length - 1, Math.floor(elapsed.value / (total / items.length)))
})
const activeChapter = computed<Payload | null>(() => chapters.value[activeChapterIndex.value] ?? null)
const microProgress = computed(() => (totalDuration.value > 0 ? Math.min(100, (elapsed.value / totalDuration.value) * 100) : 0))
const stepGroups = computed<Array<{ name: string; steps: Payload[] }>>(() => {
  const groups: Array<{ name: string; steps: Payload[] }> = []
  const index = new Map<string, number>()
  for (const step of steps.value) {
    const name = String(step.group || '其他')
    let position = index.get(name)
    if (position === undefined) {
      position = groups.length
      index.set(name, position)
      groups.push({ name, steps: [] })
    }
    groups[position].steps.push(step)
  }
  return groups
})
const selectedOptionValue = computed<string>(() => {
  const set = optionSet.value
  if (!set) return ''
  const options = optionOptions.value
  if (!options.length) return ''
  const stepId = currentStepId.value
  const manual = selectedOptions.value[stepId]
  if (manual && options.some((item) => String(item.value) === manual)) return manual
  const method = String(set.default || 'first')
  if (method === 'inherit' && set.inherit_from) {
    const inherited = String(state.value.selections?.[set.inherit_from] ?? '')
    if (inherited && options.some((item) => String(item.value) === inherited)) return inherited
  }
  const passedRaw = state.value.step_data?.[stepId]?.passed_options
  const passed = Array.isArray(passedRaw) ? passedRaw.map((item: unknown) => String(item)) : []
  if (method === 'first_unpassed') {
    const next = options.find((item) => !passed.includes(String(item.value)))
    if (next) return String(next.value)
  }
  const stored = state.value.selections?.[stepId]
  if (stored !== undefined && stored !== null && options.some((item) => String(item.value) === String(stored))) {
    return String(stored)
  }
  return String(options[0].value)
})
const currentOption = computed<Payload | null>(() => optionOptions.value.find((item) => String(item.value) === selectedOptionValue.value) ?? null)
const currentTheory = computed<Record<string, number>>(() => {
  const source = optionSet.value ? currentOption.value?.theory : measurement.value.theory
  const result: Record<string, number> = {}
  if (source && typeof source === 'object') {
    for (const [key, value] of Object.entries(source)) {
      if (typeof value === 'number' && Number.isFinite(value)) result[key] = value
    }
  }
  return result
})
const fieldMetaMap = computed<Record<string, Payload>>(() => {
  const map: Record<string, Payload> = {}
  for (const step of steps.value) {
    const stepFields = Array.isArray(step.measurement?.fields) ? step.measurement.fields : []
    for (const field of stepFields) {
      if (field.key && !map[String(field.key)]) map[String(field.key)] = field
    }
  }
  for (const key of Object.keys(currentTheory.value)) {
    if (!map[key]) map[key] = { key, label: key, unit: '', digits: 2 }
  }
  return map
})
const theoryRows = computed<Payload[]>(() => {
  const values = currentTheory.value
  const rows: Payload[] = []
  const seen = new Set<string>()
  for (const field of fields.value) {
    const key = String(field.key)
    if (values[key] !== undefined) {
      rows.push({ key, label: field.label || key, unit: field.unit || '', digits: Number(field.digits ?? 2), value: values[key] })
      seen.add(key)
    }
  }
  for (const [key, value] of Object.entries(values)) {
    if (seen.has(key)) continue
    const meta = fieldMetaMap.value[key] ?? { label: key, unit: '', digits: 2 }
    rows.push({ key, label: String(meta.label ?? key), unit: String(meta.unit ?? ''), digits: Number(meta.digits ?? 2), value })
  }
  const extras = Array.isArray(measurement.value.theory_extras) ? measurement.value.theory_extras : []
  for (const extra of extras) {
    let value = extra.value
    if ((value === undefined || value === null) && extra.field) value = values[String(extra.field)]
    if (value === undefined || value === null) continue
    rows.push({ key: `extra-${rows.length}`, label: extra.label || extra.field || '参数', unit: extra.unit || '', digits: Number(extra.digits ?? 2), value })
  }
  return rows
})
const formPreview = computed<Record<string, string | number>>(() => {
  const output: Record<string, string | number> = { ...formValues.value }
  const env: Record<string, number> = {}
  for (const constant of constants.value) {
    const value = Number(constant.value)
    if (constant.key && Number.isFinite(value)) env[String(constant.key)] = value
  }
  for (const field of fields.value) {
    if (field.computed) continue
    const raw = formValues.value[String(field.key)]
    const value = Number(raw)
    if (raw !== '' && raw !== null && raw !== undefined && Number.isFinite(value)) env[String(field.key)] = value
  }
  const specs = Array.isArray(measurement.value.computed) ? measurement.value.computed : []
  for (const field of fields.value) {
    if (!field.computed) continue
    const spec = specs.find((item: Payload) => item.key === field.key)
    if (!spec) continue
    const value = evaluateExpression(String(spec.expression || ''), env)
    if (value !== null) {
      output[String(field.key)] = value
      env[String(field.key)] = value
    }
  }
  return output
})
const recordsSummary = computed(() => {
  return records.value.map((record: Payload, index: number) => {
    const pairs = recordPairs(record)
    const deviations = pairs.map((pair) => pair.deviation).filter((value: unknown): value is number => typeof value === 'number')
    const maxDeviation = deviations.length ? Math.max(...deviations) : null
    const skipped = Boolean(record.skipped_tolerance)
    return {
      id: record.id || `record-${index}`,
      stepTitle: record.step_title || record.step_id || '',
      measureTitle: record.measure_title || '',
      option: record.option_label || record.option || '',
      valuesText: pairs.map((pair) => `${pair.label} ${formatWithUnit(pair.value, pair.unit, pair.digits)}`).join('；'),
      theoryText: pairs.map((pair) => formatWithUnit(pair.theory, pair.unit, pair.digits)).join('；'),
      deviationText: maxDeviation === null ? '—' : skipped ? '不设门槛' : `${formatNumber(maxDeviation, 2)}%`,
      hasWarning: maxDeviation !== null && !skipped && maxDeviation > tolerance.value,
      skipped,
      source: sourceLabel(record.source),
      sourceKey: String(record.source || 'atlas'),
      waveformSource: record.waveform_source ? waveformSourceLabel(record.waveform_source) : '',
    }
  })
})
const recordRows = computed<Payload[]>(() => recordsSummary.value)
const resultRows = computed<Payload[]>(() => {
  const record = lastSubmit.value?.record
  if (!record) return []
  const list = Array.isArray(record.fields) && record.fields.length ? record.fields : fields.value
  return list.map((field: Payload) => {
    const digits = Number(field.digits ?? 2)
    const unit = String(field.unit ?? '')
    const deviation = record.deviations?.[field.key]
    return {
      key: field.key,
      label: String(field.label ?? field.key),
      value: formatWithUnit(record.values?.[field.key], unit, digits),
      theory: formatWithUnit(record.theory?.[field.key], unit, digits),
      deviation,
      deviationText: typeof deviation === 'number' ? `${formatNumber(deviation, 2)}%` : '—',
    }
  })
})
const resultTitle = computed(() => {
  const result = lastSubmit.value
  if (!result) return ''
  if (result.passed) return Array.isArray(result.requires_more_options) && result.requires_more_options.length ? '本组数据已通过，请继续下一组' : '测量通过'
  return '测量未通过'
})
const resultOptionLabel = computed(() => {
  const record = lastSubmit.value?.record
  return record ? String(record.option_label || record.option || '') : ''
})
const reportState = computed<Payload | null>(() => {
  const report = state.value.report
  if (!report || typeof report !== 'object' || Array.isArray(report)) return null
  return report.status || report.round || report.content || report.score !== undefined ? report : null
})
const chatLog = computed<Payload[]>(() => (Array.isArray(state.value.chat_log) ? state.value.chat_log : []))
const quickPrompts = computed<string[]>(() => {
  const raw = assistant.value.quick_prompts
  if (!Array.isArray(raw)) return []
  return raw
    .map((item: unknown) => (typeof item === 'string' ? item : String((item as Payload)?.text ?? (item as Payload)?.prompt ?? '')))
    .filter((item: string) => Boolean(item))
})
const checkStore = (): Record<string, boolean> => {
  const stepId = currentStepId.value
  if (stepKind.value === 'measure' && optionSet.value) {
    return state.value.option_checks?.[stepId]?.[selectedOptionValue.value] ?? {}
  }
  return state.value.checks?.[stepId] ?? {}
}
const isChecked = (itemId: string): boolean => Boolean(checkStore()[itemId])
const checkDisabled = (item: Payload): boolean => {
  if (busy.value) return true
  const replace = replaceConfig.value
  if (replace && item.id === replace.check_item && replace.power_off_required && state.value.power_on) return true
  return false
}
const checksProgress = computed(() => {
  const items = activeCheckItems.value.filter((item) => item.required !== false)
  const done = items.filter((item) => isChecked(String(item.id))).length
  return { done, total: items.length }
})
const allChecksDone = computed(() => {
  const items = activeCheckItems.value.filter((item) => item.required !== false)
  return items.length === 0 || items.every((item) => isChecked(String(item.id)))
})
const componentsReady = computed(() => {
  const required = measurement.value.required_components
  if (!required || typeof required !== 'object') return true
  const current = state.value.components && typeof state.value.components === 'object' ? state.value.components : {}
  return Object.entries(required).every(([key, value]) => String(current[key] ?? '') === String(value))
})
const canRead = computed(() => {
  if (!started.value || stepKind.value !== 'measure' || busy.value) return false
  if (!allChecksDone.value || !componentsReady.value) return false
  if (measurement.value.power_required && !state.value.power_on) return false
  return true
})
const componentSummary = computed(() => {
  const current = state.value.components && typeof state.value.components === 'object' ? state.value.components : {}
  const entries = Object.entries(current)
  if (!entries.length) return '默认配置'
  const labels: Record<string, string> = {}
  for (const step of steps.value) {
    const replace = step.measurement?.replace_component
    if (replace?.key) labels[String(replace.key)] = String(replace.label || replace.key)
  }
  return entries.map(([key, value]) => `${labels[key] || key}: ${value}`).join('，')
})
const powerStateText = computed(() => (state.value.power_on ? `已接通 ±${powerVoltage.value}V` : '未接通'))
const powerButtonText = computed(() => (state.value.power_on ? '关闭电源' : `接通电源（±${powerVoltage.value}V）`))
const quizPercent = computed(() => {
  const percent = state.value.quiz_last_result?.percent
  return typeof percent === 'number' ? `${percent}%` : '—'
})
const doneMessage = computed(() => String(state.value.last_message || '所有步骤已完成，实验报告已通过批改。'))

function unwrap<T = Payload>(response: any): T {
  if (response && typeof response === 'object' && 'result' in response && 'status' in response) return response.result as T
  return response as T
}

function errorText(error: any): string {
  const dataPart = error?.response?.data ?? error?.data ?? error
  if (typeof dataPart === 'string') return dataPart
  if (Array.isArray(dataPart?.detail)) {
    return dataPart.detail.map((item: any) => item?.msg || JSON.stringify(item)).join('；')
  }
  if (typeof dataPart?.detail === 'string') return dataPart.detail
  if (typeof dataPart?.message === 'string') return dataPart.message
  if (typeof error?.message === 'string') return error.message
  return '操作失败，请稍后重试。'
}

function flash(text: string, type: NoticeType = 'info'): void {
  notice.value = { text, type }
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    notice.value = null
  }, type === 'error' ? 5200 : 3200)
}

function formatNumber(value: unknown, digits = 2): string {
  if (value === null || value === undefined || value === '') return '—'
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return number.toFixed(digits)
}

function formatWithUnit(value: unknown, unit: string | undefined, digits: number): string {
  if (value === null || value === undefined || value === '') return '—'
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return `${number.toFixed(digits)}${unit ? ` ${unit}` : ''}`
}

function fmtTheoryRow(row: Payload): string {
  return formatWithUnit(row.value, String(row.unit || ''), Number(row.digits ?? 2))
}

function clock(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return `${minutes}:${String(rest).padStart(2, '0')}`
}

function formatDuration(totalSeconds: number): string {
  if (!Number.isFinite(totalSeconds) || totalSeconds <= 0) return '课程微课'
  if (totalSeconds % 60 === 0) return `${totalSeconds / 60} 分钟`
  return `${Math.floor(totalSeconds / 60)} 分 ${Math.floor(totalSeconds % 60)} 秒`
}

function sourceLabel(source: unknown): string {
  const key = String(source || '')
  const labels: Record<string, string> = {
    atlas: 'Atlas 真实仪器',
    local: '本地规则',
    fallback: '本地回退',
    tron: 'Tron',
  }
  return labels[key] || (key || '未知')
}

function waveformSourceLabel(source: unknown): string {
  const key = String(source || '')
  if (key === 'atlas') return 'Atlas 真实波形'
  if (key === 'none') return ''
  return sourceLabel(key)
}

function gradingSourceLabel(source: unknown): string {
  const key = String(source || '')
  if (key === 'tron') return 'Tron 批改'
  if (key === 'local' || key === 'fallback') return '本地规则批改'
  return sourceLabel(key)
}

function kindLabel(kind: unknown): string {
  const labels: Record<string, string> = {
    intro: '课前准备',
    checklist: '动手确认',
    measure: '测量记录',
    report: '实验报告',
    done: '完成',
  }
  return labels[String(kind || '')] || '课程步骤'
}

function stepIcon(step: Payload): string {
  const icons: Record<string, string> = { intro: '▶', checklist: '✓', measure: '∿', report: '✎', done: '★' }
  return icons[String(step.kind || '')] || '•'
}

function evaluateExpression(expression: string, env: Record<string, number>): number | null {
  const raw = String(expression || '').trim()
  if (!raw) return null
  const tokens = raw.match(/\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|[()+\-*/]/g)
  if (!tokens) return null
  let position = 0
  const peek = (): string | undefined => tokens[position]
  const consume = (): string | undefined => tokens[position++]
  const parseExpr = (): number | null => {
    let left = parseTerm()
    if (left === null) return null
    while (peek() === '+' || peek() === '-') {
      const operator = consume()
      const right = parseTerm()
      if (right === null) return null
      left = operator === '+' ? left + right : left - right
    }
    return left
  }
  const parseTerm = (): number | null => {
    let left = parseUnary()
    if (left === null) return null
    while (peek() === '*' || peek() === '/') {
      const operator = consume()
      const right = parseUnary()
      if (right === null) return null
      if (operator === '/' && right === 0) return null
      left = operator === '*' ? left * right : left / right
    }
    return left
  }
  const parseUnary = (): number | null => {
    if (peek() === '+') {
      consume()
      return parseUnary()
    }
    if (peek() === '-') {
      consume()
      const value = parseUnary()
      return value === null ? null : -value
    }
    return parseNumber()
  }
  const parseNumber = (): number | null => {
    const token = consume()
    if (token === undefined) return null
    if (/^\d/.test(token)) return Number(token)
    if (token === '(') {
      const value = parseExpr()
      if (value === null || consume() !== ')') return null
      return value
    }
    if (/^[A-Za-z_]/.test(token)) {
      const value = env[token]
      return typeof value === 'number' && Number.isFinite(value) ? value : null
    }
    return null
  }
  const result = parseExpr()
  if (result === null || position !== tokens.length || !Number.isFinite(result)) return null
  return result
}

function recordPairs(record: Payload): Payload[] {
  let list = Array.isArray(record.fields) && record.fields.length ? record.fields : []
  if (!list.length && record.values && typeof record.values === 'object') {
    list = Object.keys(record.values).map((key) => ({ key, label: key, unit: '', digits: 2 }))
  }
  return list.map((field: Payload) => ({
    key: field.key,
    label: field.label || field.key,
    unit: field.unit || '',
    digits: Number(field.digits ?? 2),
    value: record.values?.[field.key],
    theory: record.theory?.[field.key],
    deviation: record.deviations?.[field.key],
  }))
}

function hasWaveformData(waveforms: unknown): boolean {
  if (!waveforms || typeof waveforms !== 'object') return false
  const dataPart = waveforms as Payload
  return (Array.isArray(dataPart.channels) && dataPart.channels.length > 0) || (Array.isArray(dataPart.xy) && dataPart.xy.length > 0)
}

function deviationClass(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'na'
  if (lastSubmit.value?.record?.skipped_tolerance || lastSubmit.value?.skipped_tolerance) return 'neutral'
  return value > tolerance.value ? 'bad' : 'ok'
}

function correctIndexFor(questionIndex: number): number | null {
  const result = quizResult.value
  if (!result || result.passed) return null
  const question = quizQuestions.value[questionIndex]
  const list = Array.isArray(result.wrong_questions) ? result.wrong_questions : []
  const wrong = list.find((item: Payload) => item.id === question?.id || item.question === question?.question)
  return wrong && typeof wrong.correct_index === 'number' ? wrong.correct_index : null
}

function stopTimer(): void {
  if (playTimer !== null) {
    clearInterval(playTimer)
    playTimer = null
  }
  playerPlaying.value = false
}

function togglePlay(): void {
  if (totalDuration.value <= 0) return
  if (playerPlaying.value) {
    stopTimer()
    return
  }
  if (elapsed.value >= totalDuration.value) elapsed.value = 0
  playerPlaying.value = true
  playTimer = setInterval(() => {
    elapsed.value += 1
    if (elapsed.value >= totalDuration.value) {
      elapsed.value = totalDuration.value
      stopTimer()
    }
  }, 1000)
}

function fastForward(): void {
  if (totalDuration.value <= 0) return
  elapsed.value = Math.min(totalDuration.value, elapsed.value + 30)
  if (elapsed.value >= totalDuration.value) stopTimer()
}

function jumpChapter(index: number): void {
  const count = chapters.value.length
  if (!count || totalDuration.value <= 0) return
  elapsed.value = Math.min(totalDuration.value, index * (totalDuration.value / count))
}

function syncIntroState(): void {
  const count = quizQuestions.value.length
  quizAnswers.value = Array.from({ length: count }, () => null)
  const last = state.value.quiz_last_result
  quizResult.value = last && !state.value.quiz_passed ? last : null
  if (microcourseEnabled.value && microcourseWatched.value) {
    elapsed.value = totalDuration.value
  } else {
    elapsed.value = 0
  }
}

async function ensureReportContent(): Promise<void> {
  const report = state.value.report
  if (report && typeof report === 'object' && typeof report.content === 'string' && report.content.trim() && (report.status === 'needs_revision' || report.status === 'pass')) {
    reportContent.value = report.content
    reportTouched.value = false
    return
  }
  await fetchDraft(false)
}

async function fetchDraft(announce: boolean): Promise<void> {
  if (reportLoading.value) return
  reportLoading.value = true
  try {
    const raw = await client.get_report_draft()
    const payload = unwrap<Payload>(raw)
    if (payload?.result?.draft !== undefined) {
      data.value = payload
      reportContent.value = String(payload.result.draft)
      reportTouched.value = false
      if (announce) flash('已载入课程报告草稿。', 'success')
    }
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    reportLoading.value = false
  }
}

async function onEnterStep(_stepId: string): Promise<void> {
  stopTimer()
  reading.value = null
  formValues.value = {}
  measureNote.value = ''
  lastSubmit.value = null
  reportTouched.value = false
  reportContent.value = ''
  quizResult.value = null
  quizAnswers.value = []
  elapsed.value = 0
  if (stepKind.value === 'intro') syncIntroState()
  if (stepKind.value === 'report') await ensureReportContent()
  await nextTick()
  if (mainScrollRef.value) mainScrollRef.value.scrollTop = 0
}

async function doAction(key: string, task: () => Promise<any>, options: { success?: string; forceStep?: boolean } = {}): Promise<Payload | null> {
  if (busy.value) return null
  busy.value = key
  const previousStep = currentStepId.value
  try {
    const raw = await task()
    const payload = unwrap<Payload>(raw)
    if (payload && payload.state && payload.course) {
      data.value = payload
      if (payload.state.current_step !== previousStep || options.forceStep) await onEnterStep(currentStepId.value)
    }
    if (options.success) flash(options.success, 'success')
    return payload
  } catch (error) {
    flash(errorText(error), 'error')
    return null
  } finally {
    busy.value = ''
  }
}

async function loadInitial(): Promise<void> {
  loading.value = true
  try {
    const raw = await client.get_experiment_state()
    const payload = unwrap<Payload>(raw)
    data.value = payload
    await onEnterStep(currentStepId.value)
    void refreshInstruments()
  } catch (error) {
    data.value = null
    flash(errorText(error), 'error')
  } finally {
    loading.value = false
  }
}

async function startLab(): Promise<void> {
  if (busy.value) return
  busy.value = 'start'
  try {
    const raw = await client.start_experiment()
    const payload = unwrap<Payload>(raw)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash('课程已开始，请按步骤完成实验。', 'success')
    void refreshInstruments()
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

async function performReset(): Promise<void> {
  if (busy.value) return
  if (typeof window !== 'undefined' && !window.confirm('确定要重置当前课程的全部进度吗？此操作不可撤销。')) return
  busy.value = 'reset'
  try {
    const raw = await client.reset_experiment()
    const payload = unwrap<Payload>(raw)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash('课程进度已重置。', 'info')
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

async function restart(): Promise<void> {
  if (busy.value) return
  busy.value = 'restart'
  try {
    await client.reset_experiment()
    const raw = await client.start_experiment()
    const payload = unwrap<Payload>(raw)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash('已重新开始当前课程。', 'success')
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

async function selectCourse(courseId: string): Promise<void> {
  if (busy.value || !courseId || courseId === data.value?.course_id) return
  busy.value = 'course'
  try {
    const raw = await client.select_course(courseId)
    const payload = unwrap<Payload>(raw)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash(`已切换课程：${payload.course?.title || courseId}`, 'success')
    if (payload.state?.started) void refreshInstruments()
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

function chooseCourse(courseId: string): void {
  if (courseId === data.value?.course_id) return
  void selectCourse(courseId)
}

function onCourseSelect(event: Event): void {
  const select = event.target as HTMLSelectElement
  const value = select.value
  if (busy.value || value === data.value?.course_id) {
    select.value = String(data.value?.course_id || '')
    return
  }
  void selectCourse(value)
}

async function reloadCourses(): Promise<void> {
  if (busy.value) return
  busy.value = 'courses'
  try {
    const raw = await client.reload_courses()
    const payload = unwrap<Payload>(raw)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash('课程列表已刷新。', 'success')
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

function triggerImport(): void {
  importInput.value?.click()
}

async function onImportFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || busy.value) return
  let raw: Payload
  try {
    const parsed = JSON.parse(await file.text())
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      flash('课程文件内容必须是一个 JSON 对象。', 'error')
      return
    }
    raw = parsed as Payload
  } catch {
    flash('课程文件不是有效的 JSON。', 'error')
    return
  }
  busy.value = 'import'
  try {
    const response = await client.import_course(raw)
    const payload = unwrap<Payload>(response)
    data.value = payload
    selectedOptions.value = {}
    await onEnterStep(currentStepId.value)
    flash(`课程《${payload.course?.title || raw.id || '未命名'}》已导入并切换。`, 'success')
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

function onMicroChange(event: Event): void {
  const checked = (event.target as HTMLInputElement).checked
  void toggleMicrocourse(checked)
}

async function toggleMicrocourse(checked: boolean): Promise<void> {
  if (busy.value) return
  if (checked) {
    stopTimer()
    elapsed.value = totalDuration.value
  } else {
    stopTimer()
    elapsed.value = 0
    quizResult.value = null
  }
  await doAction('micro', () => client.mark_microcourse_watched(checked))
  if (currentStepId.value === 'intro' && microcourseWatched.value) {
    elapsed.value = totalDuration.value
    stopTimer()
  }
}

function chooseQuizOption(questionIndex: number, optionIndex: number): void {
  if (busy.value || quizResult.value?.passed) return
  const next = [...quizAnswers.value]
  next[questionIndex] = optionIndex
  quizAnswers.value = next
}

function resetQuiz(): void {
  quizAnswers.value = quizQuestions.value.map(() => null)
  quizResult.value = null
}

async function submitQuiz(): Promise<void> {
  if (busy.value) return
  if (!canSubmitQuiz.value) {
    flash('请先勾选确认完成微课，再提交预习题。', 'error')
    return
  }
  if (quizAnsweredCount.value < quizQuestions.value.length) {
    flash('请回答全部预习题后再提交。', 'error')
    return
  }
  const previousStep = currentStepId.value
  const answers = quizAnswers.value.map((value) => Number(value ?? 0))
  const payload = await doAction('quiz', () => client.submit_quiz(answers))
  if (!payload) return
  const result = payload.result
  if (!result) return
  if (payload.state?.current_step === previousStep) {
    quizResult.value = result
    if (result.passed) flash(`预习题通过（${result.percent}%），进入下一步。`, 'success')
    else flash(`本次得分 ${result.percent}%，请查看讲解后重新作答。`, 'error')
  } else {
    flash(`预习题通过（${result.percent}%），进入下一步。`, 'success')
  }
}

function onCheckChange(event: Event, itemId: string): void {
  const checked = (event.target as HTMLInputElement).checked
  void toggleCheck(itemId, checked)
}

async function toggleCheck(itemId: string, checked: boolean): Promise<void> {
  if (busy.value) return
  const stepId = currentStepId.value
  const option = stepKind.value === 'measure' && optionSet.value ? selectedOptionValue.value : undefined
  const payload = await doAction(`check:${itemId}`, () => client.confirm_checklist(stepId, itemId, checked, option))
  if (!payload) return
  if (stepKind.value === 'measure' && reading.value && !allChecksDone.value) {
    reading.value = null
    formValues.value = {}
    measureNote.value = ''
  }
}

async function completeChecklist(): Promise<void> {
  if (busy.value || !allChecksDone.value) return
  await doAction('complete', () => client.complete_checklist(currentStepId.value), { success: '确认完成，进入下一步。' })
}

function chooseOption(value: string): void {
  if (busy.value || value === selectedOptionValue.value) return
  selectedOptions.value = { ...selectedOptions.value, [currentStepId.value]: value }
  reading.value = null
  formValues.value = {}
  measureNote.value = ''
  lastSubmit.value = null
}

function isOptionPassed(value: string): boolean {
  const passed = state.value.step_data?.[currentStepId.value]?.passed_options
  return Array.isArray(passed) && passed.map((item: unknown) => String(item)).includes(value)
}

function onFieldInput(key: string, event: Event): void {
  const value = (event.target as HTMLInputElement).value
  formValues.value = { ...formValues.value, [key]: value }
}

async function readData(): Promise<void> {
  if (busy.value || !canRead.value) return
  const stepId = currentStepId.value
  const option = optionSet.value ? selectedOptionValue.value : undefined
  const payload = await doAction('read', () => client.read_measurement(stepId, option))
  if (!payload) return
  const nextReading = payload.result?.reading
  if (!nextReading) return
  reading.value = nextReading
  lastSubmit.value = null
  const next: Record<string, string | number> = {}
  for (const field of fields.value) {
    const value = nextReading.values?.[field.key]
    next[String(field.key)] = typeof value === 'number' ? value : ''
  }
  formValues.value = next
  measureNote.value = ''
  flash('测量数据已读取，请核对后提交。', 'success')
}

async function submitData(): Promise<void> {
  if (busy.value || !reading.value) return
  const values: Record<string, number> = {}
  for (const field of fields.value) {
    if (field.computed) continue
    const raw = formValues.value[String(field.key)]
    const number = Number(raw)
    if (raw === '' || raw === null || raw === undefined || !Number.isFinite(number)) {
      flash(`请填写有效数值：${field.label || field.key}`, 'error')
      return
    }
    values[String(field.key)] = number
  }
  const stepId = currentStepId.value
  const option = optionSet.value ? selectedOptionValue.value : undefined
  const payload = await doAction('submit', () => client.submit_measurement(stepId, values, option, measureNote.value.trim()))
  if (!payload) return
  const result = payload.result
  if (!result) return
  if (payload.state?.current_step !== stepId) {
    flash(result.message || (result.passed ? '测量通过，已进入下一步。' : '测量未通过。'), result.passed ? 'success' : 'error')
    return
  }
  lastSubmit.value = result
  reading.value = null
  formValues.value = {}
  measureNote.value = ''
  if (result.passed) {
    flash(result.message || '本组数据已通过，请继续下一组。', 'success')
    const remaining = result.requires_more_options
    if (Array.isArray(remaining) && remaining.length) {
      selectedOptions.value = { ...selectedOptions.value, [stepId]: String(remaining[0]) }
    } else {
      const next = { ...selectedOptions.value }
      delete next[stepId]
      selectedOptions.value = next
    }
  } else {
    flash(result.message || '测量未通过，请根据提示排查后重新读取。', 'error')
  }
}

async function togglePower(): Promise<void> {
  if (busy.value) return
  const target = !state.value.power_on
  const payload = await doAction('power', () => client.power_supply_control(target, undefined))
  if (payload) flash(target ? '电源已接通。' : '电源已关闭。', 'success')
}

async function runCourseAction(action: Payload): Promise<void> {
  if (busy.value) return
  const id = String(action.id || '')
  if (!id) return
  const label = String(action.label || id)
  if (action.confirm && typeof window !== 'undefined') {
    const description = action.description ? `${action.description}\n\n` : ''
    if (!window.confirm(`${description}确认执行“${label}”？`)) return
  }
  const payload = await doAction(`action-${id}`, () =>
    client.run_course_action(id, selectedOptionValue.value || undefined, true),
  )
  if (payload) flash(`已执行操作：${label}`, 'success')
}

async function fetchDraftButton(): Promise<void> {
  await fetchDraft(true)
}

async function submitReport(): Promise<void> {
  if (busy.value || reportLoading.value) return
  const content = reportContent.value.trim()
  if (!content) {
    flash('请先填写实验报告内容。', 'error')
    return
  }
  const previousStep = currentStepId.value
  const payload = await doAction('report', () => client.submit_report(content))
  if (!payload) return
  if (payload.state?.current_step !== previousStep) {
    flash('报告已通过批改，实验完成！', 'success')
    return
  }
  const summary = payload.result?.grade?.summary
  flash(summary || '报告需要补全，请查看批改意见后重新提交。', 'error')
  reportTouched.value = true
}

function downloadReport(): void {
  const content = String(state.value.report?.content || reportContent.value || '')
  if (!content.trim()) {
    flash('暂无可导出的报告内容。', 'error')
    return
  }
  const safeName = courseTitle.value.replace(/[\\/:*?"<>|]/g, '_') || 'course'
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${safeName}-实验报告.md`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function refreshInstruments(): Promise<void> {
  instrumentsLoading.value = true
  instrumentError.value = ''
  try {
    const raw = await client.list_atlas_instruments()
    const result = unwrap<Payload>(raw)
    if (result && result.success === false) {
      instruments.value = []
      instrumentSummary.value = null
      instrumentError.value = String(result.error || 'Atlas 暂时不可用，请检查平台仪器管理应用。')
      return
    }
    if (result && Array.isArray(result.instruments)) {
      instruments.value = result.instruments
      instrumentSummary.value = result.summary && typeof result.summary === 'object' ? result.summary : null
      instrumentError.value = result.error ? String(result.error) : ''
      return
    }
    instruments.value = []
    instrumentSummary.value = null
    instrumentError.value = String(result?.error || 'Atlas 返回了无法识别的结果。')
  } catch (error) {
    instruments.value = []
    instrumentSummary.value = null
    instrumentError.value = errorText(error)
  } finally {
    instrumentsLoading.value = false
  }
}

function connectionLabel(instrument: Payload): string {
  const key = String(instrument.connection || '').toUpperCase()
  const labels: Record<string, string> = {
    AVAILABLE: '在线',
    CONNECTED: '已连接',
    ONLINE: '在线',
    OFFLINE: '离线',
    ERROR: '异常',
    BUSY: '占用中',
  }
  return labels[key] || String(instrument.connection || '未知')
}

function connectionClass(instrument: Payload): string {
  const key = String(instrument.connection || '').toUpperCase()
  if (['AVAILABLE', 'CONNECTED', 'ONLINE'].includes(key)) return 'online'
  return 'offline'
}

async function testInstrument(deviceKey: string): Promise<void> {
  if (busy.value) return
  busy.value = `test:${deviceKey}`
  try {
    const raw = await client.test_atlas_instrument(deviceKey)
    const result = unwrap<Payload>(raw)
    if (result?.success) flash('仪器连接测试成功。', 'success')
    else flash(String(result?.error || '仪器连接测试失败，请在 Atlas 中检查仪器状态。'), 'error')
  } catch (error) {
    flash(errorText(error), 'error')
  } finally {
    busy.value = ''
  }
}

async function sendChat(preset?: string): Promise<void> {
  if (busy.value || chatLoading.value) return
  const question = String(preset ?? chatInput.value).trim()
  if (!question) return
  if (!preset) chatInput.value = ''
  chatLoading.value = true
  try {
    const payload = await doAction('ask', () => client.ask_tron(question, ''))
    if (payload) {
      await nextTick()
      if (chatListRef.value) chatListRef.value.scrollTop = chatListRef.value.scrollHeight
    } else if (!preset) {
      chatInput.value = question
    }
  } finally {
    chatLoading.value = false
  }
}

onMounted(() => {
  void loadInitial()
})

onBeforeUnmount(() => {
  stopTimer()
  if (noticeTimer) clearTimeout(noticeTimer)
})
</script>

<style scoped>
:global(html),
:global(body),
:global(#app) {
  height: 100%;
  margin: 0;
  overflow: hidden;
}

.lab {
  --bg: #f2f5fb;
  --panel: #ffffff;
  --ink: #0f172a;
  --muted: #64748b;
  --line: #e2e8f0;
  --primary: #2563eb;
  --primary-dark: #1d4ed8;
  --primary-soft: #eff6ff;
  --ok: #15803d;
  --ok-soft: #f0fdf4;
  --bad: #b91c1c;
  --bad-soft: #fef2f2;
  --warn: #b45309;
  --shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 10px 28px rgba(15, 23, 42, 0.05);
  position: relative;
  height: 100vh;
  max-height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  color: var(--ink);
  background: linear-gradient(180deg, #f8fafc 0%, var(--bg) 100%);
  font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif;
  font-size: 13px;
  line-height: 1.5;
  text-align: left;
}

.lab *,
.lab *::before,
.lab *::after {
  box-sizing: border-box;
}

.lab button,
.lab input,
.lab select,
.lab textarea {
  font-family: inherit;
}

.hidden-input {
  display: none;
}

.topbar {
  flex: 0 0 auto;
  min-height: 62px;
  padding: 10px 22px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  background: rgba(255, 255, 255, 0.92);
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(12px);
  z-index: 10;
}

.brand {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.brand-mark {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 11px;
  display: grid;
  place-items: center;
  color: #ffffff;
  background: linear-gradient(135deg, #2563eb, #0ea5e9);
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.24);
}

.brand-text {
  min-width: 0;
}

.brand-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.brand-title-row h1 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 0.2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.brand-text p {
  margin: 2px 0 0;
  max-width: 520px;
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.badge {
  flex-shrink: 0;
  font-size: 10px;
  font-weight: 700;
  color: var(--primary-dark);
  background: var(--primary-soft);
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  padding: 2px 8px;
  white-space: nowrap;
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: nowrap;
  min-width: 0;
}

.course-picker {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
}

.course-picker select {
  max-width: 210px;
  height: 32px;
  padding: 0 26px 0 9px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: #334155;
  background: #ffffff;
  font-size: 12px;
  outline: none;
  cursor: pointer;
}

.course-picker select:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.btn {
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 13px;
  border: 1px solid transparent;
  border-radius: 9px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
  white-space: nowrap;
  cursor: pointer;
  color: var(--ink);
  background: #ffffff;
  transition: all 0.15s ease;
}

.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn.primary {
  color: #ffffff;
  background: linear-gradient(135deg, #2563eb, #1d4ed8);
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.22);
}

.btn.primary:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 8px 20px rgba(37, 99, 235, 0.28);
}

.btn.subtle {
  color: #334155;
  background: #ffffff;
  border-color: var(--line);
}

.btn.subtle:hover:not(:disabled) {
  color: var(--primary-dark);
  border-color: #93c5fd;
  background: #f8fbff;
}

.btn.danger-subtle {
  color: #b91c1c;
  background: #ffffff;
  border-color: #fecaca;
}

.btn.danger-subtle:hover:not(:disabled) {
  background: #fef2f2;
}

.btn.small {
  padding: 6px 10px;
  border-radius: 8px;
  font-size: 11px;
}

.btn.tiny {
  padding: 4px 8px;
  border-radius: 7px;
  font-size: 10px;
}

.btn.big {
  padding: 12px 26px;
  border-radius: 11px;
  font-size: 14px;
}

.spinner {
  width: 26px;
  height: 26px;
  border: 3px solid #dbeafe;
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  flex-shrink: 0;
}

.spinner.small {
  width: 13px;
  height: 13px;
  border-width: 2px;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.notice {
  position: fixed;
  top: 74px;
  right: 22px;
  z-index: 60;
  max-width: 420px;
  padding: 10px 14px;
  border: 1px solid;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
  background: #ffffff;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.14);
}

.notice.success {
  color: #166534;
  border-color: #bbf7d0;
  background: #f0fdf4;
}

.notice.error {
  color: #991b1b;
  border-color: #fecaca;
  background: #fef2f2;
}

.notice.info {
  color: #1e40af;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

.center-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 24px;
  color: var(--muted);
}

.empty-mark {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  font-size: 22px;
  font-weight: 700;
  color: #b45309;
  background: #fffbeb;
  border: 1px solid #fde68a;
}

.card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 15px;
  box-shadow: var(--shadow);
}

.side-card {
  padding: 14px;
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.card-head h3 {
  margin: 2px 0 0;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.35;
}

.kicker {
  display: block;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.9px;
  color: #3b82f6;
  text-transform: uppercase;
}

.muted {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
}

.small {
  font-size: 11px;
}

.tiny {
  font-size: 10px;
}

.pill {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding: 3px 9px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
  color: #475569;
  background: #f1f5f9;
  white-space: nowrap;
}

.pill.done {
  color: var(--ok);
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.start-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 26px 26px 34px;
}

.start-screen {
  max-width: 1260px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 20px;
  align-items: start;
}

.start-hero {
  padding: 32px 34px 28px;
  border: 1px solid #dbeafe;
  border-radius: 22px;
  background: radial-gradient(900px 340px at 0% 0%, #e0f2fe 0%, transparent 55%), linear-gradient(160deg, #ffffff 0%, #f8fbff 100%);
  box-shadow: var(--shadow);
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.1px;
  color: var(--primary);
  text-transform: uppercase;
}

.start-hero h2 {
  margin: 0;
  font-size: 30px;
  line-height: 1.25;
  letter-spacing: -0.3px;
}

.lead {
  margin: 12px 0 0;
  max-width: 720px;
  color: #475569;
  font-size: 14px;
  line-height: 1.8;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 24px;
}

.feature-card {
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.82);
}

.feature-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  margin-bottom: 9px;
  border-radius: 9px;
  font-size: 14px;
  font-weight: 700;
  color: var(--primary-dark);
  background: var(--primary-soft);
}

.feature-card.amber .feature-icon {
  color: #b45309;
  background: #fffbeb;
}

.feature-card.green .feature-icon {
  color: var(--ok);
  background: var(--ok-soft);
}

.feature-card h3 {
  margin: 0 0 4px;
  font-size: 13px;
}

.feature-card p {
  margin: 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.65;
}

.start-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 22px;
}

.start-hint {
  color: var(--muted);
  font-size: 11px;
}

.start-note {
  margin: 14px 0 0;
  color: #64748b;
  font-size: 11px;
  line-height: 1.6;
}

.start-aside {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.course-list {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.course-item {
  width: 100%;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 10px;
  text-align: left;
  border: 1px solid var(--line);
  border-radius: 11px;
  background: #ffffff;
  cursor: pointer;
  transition: all 0.15s ease;
}

.course-item:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #f8fbff;
}

.course-item.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.08);
}

.course-item:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.course-item-main {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.course-item-main strong {
  font-size: 12px;
  color: #1e293b;
  line-height: 1.4;
}

.course-item-main small {
  color: var(--muted);
  font-size: 10px;
  line-height: 1.45;
}

.course-item-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  flex-shrink: 0;
  color: #64748b;
  font-size: 10px;
  white-space: nowrap;
}

.course-actions {
  display: flex;
  gap: 6px;
  margin-top: 10px;
}

.course-errors {
  margin-top: 10px;
  padding: 9px;
  border: 1px solid #fecaca;
  border-radius: 9px;
  color: #991b1b;
  background: #fef2f2;
  font-size: 10px;
  line-height: 1.5;
}

.course-errors strong {
  display: block;
  margin-bottom: 4px;
}

.course-errors p {
  margin: 2px 0 0;
  word-break: break-word;
}

.framework-card h3 {
  margin: 2px 0 8px;
  font-size: 15px;
}

.plain-list {
  margin: 0;
  padding-left: 17px;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.8;
}

.workspace {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr) 318px;
  gap: 13px;
  align-items: stretch;
  padding: 13px 17px 15px;
  overflow: hidden;
}

.sidebar {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 11px;
  overflow: hidden;
}

.rightbar {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 11px;
  overflow: hidden;
}

.progress-card {
  flex-shrink: 0;
  padding: 12px 13px;
}

.progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 7px;
  color: #475569;
  font-size: 11px;
  font-weight: 600;
}

.progress-head strong {
  color: var(--primary-dark);
  font-size: 18px;
  line-height: 1;
}

.progress-track {
  height: 7px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}

.progress-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #3b82f6, #0ea5e9);
  transition: width 0.3s ease;
}

.progress-card .muted {
  margin-top: 7px;
  font-size: 10px;
}

.steps-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 12px 10px 7px;
}

.steps-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px 4px;
}

.steps-card-head h3 {
  margin: 0;
  font-size: 13px;
}

.step-groups {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
  scrollbar-width: thin;
  scrollbar-color: #cbd5e1 transparent;
}

.step-group + .step-group {
  margin-top: 8px;
}

.step-group h4 {
  margin: 0 6px 4px;
  color: #94a3b8;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.7px;
  text-transform: uppercase;
}

.step-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.step-row {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  padding: 4px 5px;
  border-radius: 8px;
  color: #64748b;
}

.step-row.current {
  color: var(--primary-dark);
  background: linear-gradient(135deg, #eff6ff, #f0f9ff);
  box-shadow: inset 0 0 0 1px #bfdbfe;
}

.step-row.done {
  color: #334155;
}

.step-row.skipped {
  opacity: 0.72;
}

.step-dot {
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 7px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 10px;
  font-weight: 700;
}

.step-row.current .step-dot {
  color: #ffffff;
  border-color: var(--primary);
  background: var(--primary);
}

.step-row.done .step-dot {
  color: var(--ok);
  border-color: #bbf7d0;
  background: #dcfce7;
}

.step-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.25;
}

.step-text strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 600;
}

.step-text small {
  margin-top: 1px;
  color: #94a3b8;
  font-size: 9px;
}

.step-row.current .step-text small {
  color: #3b82f6;
}

.main-scroll {
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overflow-anchor: none;
  overscroll-behavior: contain;
  padding-right: 4px;
  padding-bottom: 8px;
  scrollbar-width: thin;
  scrollbar-color: #cbd5e1 transparent;
}

.main-scroll::-webkit-scrollbar {
  width: 8px;
}

.main-scroll::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: #cbd5e1;
}

.step-banner {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 10px;
  padding: 2px 2px 0;
}

.step-banner-main {
  min-width: 0;
}

.banner-kicker {
  color: var(--primary);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.4px;
}

.step-banner h2 {
  margin: 4px 0 3px;
  font-size: 19px;
  line-height: 1.32;
  font-weight: 700;
}

.step-banner p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
}

.kind-chip {
  flex-shrink: 0;
  padding: 4px 10px;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  color: var(--primary-dark);
  background: var(--primary-soft);
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.kind-chip.report {
  color: #92400e;
  border-color: #fde68a;
  background: #fffbeb;
}

.kind-chip.done {
  color: var(--ok);
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.step-content {
  display: flex;
  flex-direction: column;
  gap: 11px;
}

.card:not(.side-card) {
  padding: 16px;
}

.duration-pill {
  flex-shrink: 0;
  padding: 3px 9px;
  border: 1px solid #dbeafe;
  border-radius: 999px;
  color: #1d4ed8;
  background: #f8fbff;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.player {
  margin-top: 11px;
  padding: 13px 14px;
  border: 1px solid #dbeafe;
  border-radius: 13px;
  background: linear-gradient(180deg, #f8fbff, #eff6ff);
}

.player-top {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.rec-dot {
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: 50%;
  background: #ef4444;
  box-shadow: 0 0 0 4px rgba(239, 68, 68, 0.12);
}

.player-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 600;
  color: #1e3a8a;
}

.player-time {
  margin-left: auto;
  flex-shrink: 0;
  color: #64748b;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.chapter-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin: 10px 0;
}

.chapter-pill {
  padding: 4px 8px;
  border: 1px solid #dbeafe;
  border-radius: 999px;
  color: #475569;
  background: #ffffff;
  font-size: 10px;
  cursor: pointer;
}

.chapter-pill.active {
  color: #ffffff;
  border-color: var(--primary);
  background: var(--primary);
}

.chapter-pill.seen {
  color: #1d4ed8;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.chapter-body {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-height: 58px;
}

.wave-bars {
  display: flex;
  align-items: center;
  gap: 2px;
  height: 38px;
  flex-shrink: 0;
  opacity: 0.6;
}

.wave-bars span {
  display: block;
  width: 2px;
  border-radius: 2px;
  background: #60a5fa;
  animation: wave 1.15s ease-in-out infinite alternate;
}

@keyframes wave {
  from {
    transform: scaleY(0.45);
  }
  to {
    transform: scaleY(1);
  }
}

.chapter-body p {
  margin: 0;
  color: #334155;
  font-size: 12px;
  line-height: 1.8;
}

.player-progress {
  height: 4px;
  margin-top: 10px;
  border-radius: 999px;
  background: #dbeafe;
  overflow: hidden;
}

.player-progress div {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #3b82f6, #0ea5e9);
  transition: width 0.25s linear;
}

.player-controls {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 9px;
}

.icon-btn {
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 8px;
  color: #334155;
  background: #ffffff;
  font-size: 12px;
  cursor: pointer;
}

.icon-btn:hover:not(:disabled) {
  border-color: #93c5fd;
  color: var(--primary-dark);
  background: #f8fbff;
}

.icon-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.check-row {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin-top: 8px;
  padding: 9px 11px;
  border: 1px solid var(--line);
  border-radius: 11px;
  background: #ffffff;
  cursor: pointer;
  transition: all 0.15s ease;
}

.check-row:hover:not(.disabled) {
  border-color: #93c5fd;
}

.check-row.checked {
  border-color: #86efac;
  background: #f0fdf4;
}

.check-row.disabled {
  opacity: 0.62;
  cursor: not-allowed;
}

.check-row input[type="checkbox"],
.check-card input[type="checkbox"] {
  width: 17px;
  height: 17px;
  flex-shrink: 0;
  margin: 2px 0 0;
  accent-color: var(--primary);
  cursor: pointer;
}

.check-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.check-text strong {
  color: #334155;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
}

.check-row.checked .check-text strong {
  color: #166534;
}

.check-text small {
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
}

.micro-check {
  margin-top: 12px;
  background: rgba(255, 255, 255, 0.78);
}

.quiz-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 12px;
}

.quiz-item {
  padding: 12px 13px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: #fcfdff;
}

.quiz-title {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.quiz-title > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.quiz-title strong {
  color: #1e293b;
  font-size: 12px;
  line-height: 1.6;
}

.quiz-title small {
  color: #94a3b8;
  font-size: 10px;
}

.quiz-index {
  width: 21px;
  height: 21px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border-radius: 7px;
  color: var(--primary-dark);
  background: var(--primary-soft);
  font-size: 11px;
  font-weight: 700;
}

.options {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 9px;
}

.option {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  text-align: left;
  border: 1px solid var(--line);
  border-radius: 9px;
  color: #334155;
  background: #ffffff;
  font-size: 12px;
  line-height: 1.55;
  cursor: pointer;
  transition: all 0.15s ease;
}

.option:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #f8fbff;
}

.option:disabled {
  cursor: default;
}

.option.selected {
  color: var(--primary-dark);
  border-color: var(--primary);
  background: var(--primary-soft);
}

.option.wrong {
  color: #991b1b;
  border-color: #fca5a5;
  background: #fef2f2;
}

.option.correct {
  color: #166534;
  border-color: #86efac;
  background: #f0fdf4;
}

.option-letter {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border-radius: 6px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 10px;
  font-weight: 700;
}

.option.selected .option-letter {
  color: #ffffff;
  background: var(--primary);
}

.option.wrong .option-letter {
  color: #ffffff;
  background: #ef4444;
}

.option.correct .option-letter {
  color: #ffffff;
  background: #22c55e;
}

.quiz-result {
  margin-top: 12px;
  padding: 11px 12px;
  border: 1px solid;
  border-radius: 11px;
}

.quiz-result.ok {
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.quiz-result.bad {
  border-color: #fecaca;
  background: #fff7f7;
}

.quiz-result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 5px;
  font-size: 11px;
}

.quiz-result-head strong {
  font-size: 12px;
}

.quiz-result.ok .quiz-result-head strong {
  color: var(--ok);
}

.quiz-result.bad .quiz-result-head strong {
  color: var(--bad);
}

.quiz-result > p {
  margin: 0 0 6px;
  color: #475569;
  font-size: 12px;
  line-height: 1.65;
}

.wrong-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin-top: 8px;
}

.wrong-item {
  padding: 8px 9px;
  border: 1px solid #fee2e2;
  border-radius: 9px;
  background: #ffffff;
}

.wrong-item strong {
  color: #991b1b;
  font-size: 11px;
}

.wrong-item p {
  margin: 3px 0 0;
  color: #475569;
  font-size: 11px;
  line-height: 1.6;
}

.knowledge {
  color: var(--primary-dark) !important;
}

.ai-explain {
  margin-top: 9px;
  padding: 8px 9px;
  border: 1px solid #dbeafe;
  border-radius: 9px;
  background: #f8fbff;
}

.ai-explain p {
  margin: 4px 0 0;
  color: #334155;
  font-size: 11px;
  line-height: 1.7;
}

.ai-tag {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 999px;
  color: var(--primary-dark);
  background: #dbeafe;
  font-size: 9px;
  font-weight: 700;
}

.quiz-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 13px;
}

.quiz-actions {
  display: flex;
  gap: 7px;
}

.hint-line {
  display: block;
  margin-top: 7px;
  color: var(--warn);
  font-size: 11px;
  line-height: 1.5;
}

.callout {
  margin-top: 12px;
  padding: 9px 11px;
  border: 1px solid #fde68a;
  border-radius: 10px;
  color: #92400e;
  background: #fffbeb;
  font-size: 11px;
  line-height: 1.65;
}

.callout.subtle {
  border-color: #dbeafe;
  color: #1e40af;
  background: #f8fbff;
}

.equipment-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(205px, 1fr));
  gap: 8px;
  margin-top: 12px;
}

.check-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 42px 10px 10px;
  border: 1px solid var(--line);
  border-radius: 11px;
  background: #ffffff;
  cursor: pointer;
  transition: all 0.15s ease;
}

.check-card:hover:not(.disabled) {
  border-color: #93c5fd;
}

.check-card.checked {
  border-color: #86efac;
  background: #f0fdf4;
}

.check-card.disabled {
  opacity: 0.62;
  cursor: not-allowed;
}

.check-card-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.check-icon {
  font-size: 14px;
  line-height: 1.1;
}

.check-card-body strong {
  color: #334155;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
}

.check-card.checked .check-card-body strong {
  color: #166534;
}

.check-card-body small {
  color: var(--muted);
  font-size: 10px;
  line-height: 1.5;
}

.required-tag {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 1px 5px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: #94a3b8;
  background: #f8fafc;
  font-size: 9px;
  white-space: nowrap;
}

.wire-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  gap: 13px;
  align-items: start;
  margin-top: 12px;
}

.wire-layout.plain {
  grid-template-columns: 1fr;
}

.wire-diagram {
  min-width: 0;
  padding: 7px;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  overflow: hidden;
}

.wire-checks h4 {
  margin: 0 0 3px;
  font-size: 12px;
}

.wire-checks > .muted {
  margin-bottom: 4px;
}

.checklist-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 13px;
  padding-top: 11px;
  border-top: 1px solid #f1f5f9;
}

.power-card,
.replace-card {
  padding: 14px 16px;
}

.power-state {
  flex-shrink: 0;
  padding: 3px 9px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: #64748b;
  background: #f8fafc;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.power-state.on {
  color: var(--ok);
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.power-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 9px;
}

.actions-card {
  padding: 14px 16px;
}

.action-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 6px;
}

.action-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.action-item strong {
  color: var(--ink);
  font-size: 12px;
}

.action-item p {
  margin: 2px 0 0;
}

.replace-target {
  flex-shrink: 0;
  padding: 3px 9px;
  border: 1px solid #fde68a;
  border-radius: 999px;
  color: #92400e;
  background: #fffbeb;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.replace-card > p {
  margin: 0 0 5px;
  color: #475569;
  font-size: 12px;
  line-height: 1.7;
}

.replace-status {
  margin-top: 7px !important;
  color: #334155 !important;
  font-size: 11px !important;
}

.section-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
  color: #475569;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.2px;
}

.section-label.sub {
  margin-top: 9px;
}

.option-section,
.manual-checks,
.theory-box {
  margin-top: 13px;
  padding-top: 12px;
  border-top: 1px solid #f1f5f9;
}

.option-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.option-pill {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 1px;
  padding: 7px 11px;
  border: 1px solid var(--line);
  border-radius: 10px;
  color: #475569;
  background: #ffffff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.option-pill small {
  font-size: 9px;
  font-weight: 400;
  color: #94a3b8;
}

.option-pill:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #f8fbff;
}

.option-pill.active {
  color: var(--primary-dark);
  border-color: var(--primary);
  background: var(--primary-soft);
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.07);
}

.option-pill.passed {
  border-color: #86efac;
}

.option-pill.passed small {
  color: #15803d;
}

.pill-check {
  position: absolute;
  top: -5px;
  right: -5px;
  width: 16px;
  height: 16px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  color: #ffffff;
  background: #22c55e;
  font-size: 10px;
  font-weight: 700;
}

.theory-foundation {
  margin-bottom: 5px;
}

.theory-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 7px;
}

.theory-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  background: #f8fafc;
}

.theory-item small {
  color: #64748b;
  font-size: 10px;
  line-height: 1.4;
}

.theory-item strong {
  color: #1e3a8a;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.formula-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 7px;
}

.formula-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 3px 8px;
  padding: 6px 9px;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
  background: #fcfdff;
  font-size: 10px;
  line-height: 1.5;
}

.formula-label {
  color: #475569;
  font-weight: 600;
}

.formula-row code {
  color: var(--primary-dark);
  font-family: "Cascadia Code", Consolas, monospace;
  font-size: 11px;
  background: #eff6ff;
  padding: 1px 5px;
  border-radius: 5px;
}

.formula-row small {
  width: 100%;
  color: #94a3b8;
}

.measure-buttons {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
  margin-top: 13px;
}

.measure-buttons > .hint-line {
  margin-top: 0;
}

.reading-panel {
  margin-top: 13px;
  padding: 13px 14px;
  border: 1px solid #dbeafe;
  border-radius: 12px;
  background: linear-gradient(180deg, #f8fbff, #f2f7ff);
}

.reading-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 9px;
}

.reading-head > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.reading-head strong {
  color: #1e3a8a;
  font-size: 12px;
}

.reading-head small {
  color: #64748b;
  font-size: 10px;
  line-height: 1.5;
  word-break: break-word;
}

.source-chip {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding: 2px 7px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: #475569;
  background: #f1f5f9;
  font-size: 9px;
  font-weight: 700;
  white-space: nowrap;
}

.source-chip.atlas {
  color: var(--ok);
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
  gap: 9px;
}

.field-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.field-item label,
.note-field > span {
  color: #475569;
  font-size: 11px;
  font-weight: 600;
}

.input {
  width: 100%;
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: var(--ink);
  background: #ffffff;
  font-size: 12px;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.input:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.input:disabled {
  color: #64748b;
  background: #f8fafc;
}

.computed-value {
  padding: 7px 9px;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
  color: var(--primary-dark);
  background: #ffffff;
  font-size: 12px;
  font-weight: 700;
}

.computed-value small {
  color: var(--muted);
  font-weight: 400;
}

.note-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 10px;
}

.wave-section {
  margin-top: 13px;
}

.wave-section .muted {
  margin-bottom: 5px;
}

.submit-result {
  margin-top: 13px;
  padding: 11px 12px;
  border: 1px solid;
  border-radius: 11px;
}

.submit-result.ok {
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.submit-result.bad {
  border-color: #fecaca;
  background: #fff7f7;
}

.result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 9px;
  margin-bottom: 4px;
}

.result-head strong {
  font-size: 12px;
}

.submit-result.ok .result-head strong {
  color: var(--ok);
}

.submit-result.bad .result-head strong {
  color: var(--bad);
}

.submit-result > p {
  margin: 0;
  color: #475569;
  font-size: 11px;
  line-height: 1.65;
}

.diagnostics {
  margin-top: 8px;
  padding: 8px 9px;
  border: 1px solid #fee2e2;
  border-radius: 9px;
  background: #ffffff;
}

.diagnostics strong {
  color: #991b1b;
  font-size: 11px;
}

.diagnostics ul {
  margin: 4px 0 0;
  padding-left: 17px;
  color: #475569;
  font-size: 11px;
  line-height: 1.7;
}

.table-wrap {
  margin-top: 9px;
  overflow-x: auto;
  border-radius: 8px;
}

.result-table {
  width: 100%;
  border-collapse: collapse;
  color: #334155;
  background: #ffffff;
  font-size: 11px;
}

.result-table th {
  padding: 6px 8px;
  text-align: left;
  border-bottom: 1px solid var(--line);
  color: #94a3b8;
  background: #f8fafc;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.result-table td {
  padding: 6px 8px;
  border-bottom: 1px solid #f1f5f9;
  line-height: 1.5;
}

.result-table tr:last-child td {
  border-bottom: none;
}

td.bad {
  color: var(--bad);
  font-weight: 700;
}

td.ok {
  color: var(--ok);
}

td.neutral {
  color: var(--warn);
}

td.na {
  color: #94a3b8;
}

.records-card .table-scroll {
  margin-top: 8px;
  overflow-x: auto;
  border: 1px solid var(--line);
  border-radius: 10px;
}

.records-table {
  width: 100%;
  min-width: 690px;
  border-collapse: collapse;
  color: #334155;
  font-size: 11px;
}

.records-table th {
  padding: 7px 9px;
  text-align: left;
  border-bottom: 1px solid var(--line);
  color: #64748b;
  background: #f8fafc;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.records-table td {
  padding: 7px 9px;
  vertical-align: top;
  border-bottom: 1px solid #f1f5f9;
  line-height: 1.55;
  word-break: break-word;
}

.records-table tr:last-child td {
  border-bottom: none;
}

.records-table td strong {
  display: block;
  font-size: 11px;
}

.records-table td small {
  display: block;
  margin-top: 2px;
  color: #94a3b8;
  font-size: 9px;
}

.report-toolbar {
  margin-bottom: 8px;
}

.report-editor-wrap {
  margin-top: 10px;
}

.report-editor {
  display: block;
  width: 100%;
  height: 330px;
  padding: 11px 12px;
  resize: vertical;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  color: #1e293b;
  background: #fcfdff;
  font-family: "Cascadia Code", Consolas, "Courier New", monospace;
  font-size: 12px;
  line-height: 1.7;
  outline: none;
}

.report-editor:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.report-meta {
  display: flex;
  justify-content: flex-end;
  gap: 9px;
  margin-top: 5px;
  color: #94a3b8;
  font-size: 10px;
}

.report-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.grade-panel {
  margin-top: 12px;
  padding: 12px 13px;
  border: 1px solid;
  border-radius: 11px;
}

.grade-panel.ok {
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.grade-panel.bad {
  border-color: #fecaca;
  background: #fff7f7;
}

.grade-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 5px;
}

.grade-head > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.grade-head strong {
  font-size: 12px;
}

.grade-panel.ok .grade-head strong {
  color: var(--ok);
}

.grade-panel.bad .grade-head strong {
  color: var(--bad);
}

.grade-head small {
  color: #64748b;
  font-size: 10px;
}

.grade-score {
  color: #1e3a8a;
  font-size: 25px;
  font-weight: 800;
  line-height: 1;
}

.grade-score small {
  font-size: 10px;
  font-weight: 500;
  color: #64748b;
}

.grade-panel > p {
  margin: 0 0 6px;
  color: #475569;
  font-size: 12px;
  line-height: 1.7;
}

.grade-list {
  margin-top: 7px;
  padding: 8px 9px;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  background: #ffffff;
}

.grade-list strong {
  color: #475569;
  font-size: 11px;
}

.grade-list ul {
  margin: 4px 0 0;
  padding-left: 17px;
  color: #475569;
  font-size: 11px;
  line-height: 1.7;
}

.grade-list.missing {
  border-color: #fecaca;
}

.grade-list.missing strong {
  color: #991b1b;
}

.done-card {
  position: relative;
  overflow: hidden;
  padding: 27px 24px !important;
  text-align: center;
  background: radial-gradient(600px 180px at 50% 0%, #dbeafe 0%, transparent 70%), #ffffff;
}

.done-burst {
  width: 52px;
  height: 52px;
  margin: 0 auto 11px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  color: #ffffff;
  background: linear-gradient(135deg, #22c55e, #15803d);
  font-size: 26px;
  font-weight: 700;
  box-shadow: 0 10px 24px rgba(21, 128, 61, 0.25);
}

.done-card h2 {
  margin: 4px 0 6px;
  font-size: 23px;
}

.done-card > .muted {
  max-width: 640px;
  margin: 0 auto;
}

.done-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
  margin: 18px auto 0;
  max-width: 520px;
}

.done-stats > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.82);
}

.done-stats strong {
  color: #1e3a8a;
  font-size: 20px;
}

.done-stats span {
  color: #64748b;
  font-size: 10px;
}

.done-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 18px;
}

.instruments-card {
  flex: 0 0 auto;
  max-height: 38%;
  padding: 13px 14px;
  overflow-y: auto;
  scrollbar-width: thin;
}

.summary-row {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 10px;
  margin-bottom: 6px;
  color: #64748b;
  font-size: 10px;
}

.summary-online {
  color: var(--ok);
  font-weight: 600;
}

.inline-alert {
  margin-bottom: 7px;
  padding: 8px 9px;
  border: 1px solid #fecaca;
  border-radius: 9px;
  color: #991b1b;
  background: #fef2f2;
  font-size: 10px;
  line-height: 1.55;
  word-break: break-word;
}

.instrument-list {
  list-style: none;
  margin: 7px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.instrument-item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 9px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #fcfdff;
}

.instrument-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.instrument-main strong {
  color: #1e293b;
  font-size: 11px;
  line-height: 1.4;
}

.instrument-main small {
  color: #64748b;
  font-size: 10px;
  line-height: 1.45;
}

.instrument-main code {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #64748b;
  font-family: Consolas, monospace;
  font-size: 9px;
}

.instrument-actions {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 5px;
  flex-shrink: 0;
}

.conn {
  padding: 2px 6px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: #64748b;
  background: #f8fafc;
  font-size: 9px;
  font-weight: 600;
  white-space: nowrap;
}

.conn.online {
  color: var(--ok);
  border-color: #bbf7d0;
  background: var(--ok-soft);
}

.conn.offline {
  color: #b45309;
  border-color: #fde68a;
  background: #fffbeb;
}

.instruments-card > .muted.tiny {
  margin-top: 7px;
  font-size: 10px;
}

.chat-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 13px 14px;
  overflow: hidden;
}

.chat-list {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 9px;
  overflow-y: auto;
  padding: 2px 2px 7px;
  scrollbar-width: thin;
  scrollbar-color: #cbd5e1 transparent;
}

.chat-empty {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 11px;
  border: 1px dashed #dbeafe;
  border-radius: 11px;
  background: #f8fbff;
}

.chat-empty p {
  margin: 0;
  color: #64748b;
  font-size: 11px;
  line-height: 1.7;
}

.chat-avatar {
  width: 27px;
  height: 27px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border-radius: 9px;
  color: #ffffff;
  background: linear-gradient(135deg, #2563eb, #0ea5e9);
  font-size: 11px;
  font-weight: 700;
}

.chat-avatar.small {
  width: 22px;
  height: 22px;
  border-radius: 7px;
  font-size: 10px;
}

.chat-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}

.chat-row.user {
  justify-content: flex-end;
}

.bubble {
  max-width: 86%;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 11px;
  background: #ffffff;
}

.bubble p {
  margin: 0;
  color: #334155;
  font-size: 11px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.bubble small {
  display: block;
  margin-top: 4px;
  color: #94a3b8;
  font-size: 9px;
}

.chat-row.user .bubble {
  border-color: #bfdbfe;
  background: var(--primary-soft);
}

.chat-row.user .bubble p {
  color: #1e3a8a;
}

.quick-prompts {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding-top: 8px;
  flex-shrink: 0;
}

.quick-prompt {
  max-width: 100%;
  padding: 4px 8px;
  border: 1px solid #dbeafe;
  border-radius: 999px;
  color: var(--primary-dark);
  background: #f8fbff;
  font-size: 10px;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
}

.quick-prompt:hover:not(:disabled) {
  background: var(--primary-soft);
}

.quick-prompt:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.chat-form {
  display: flex;
  gap: 6px;
  padding-top: 8px;
  flex-shrink: 0;
}

.chat-input {
  flex: 1;
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  color: var(--ink);
  background: #ffffff;
  font-size: 11px;
  outline: none;
}

.chat-input:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.typing span {
  display: inline-block;
  width: 5px;
  height: 5px;
  margin-right: 3px;
  border-radius: 50%;
  background: #60a5fa;
  animation: typing 1s ease-in-out infinite;
}

.typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.typing span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes typing {
  0%,
  60%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-2px);
  }
}

@media (max-width: 1260px) {
  .workspace {
    grid-template-columns: 206px minmax(0, 1fr) 288px;
    gap: 11px;
    padding: 11px 13px;
  }

  .topbar {
    padding: 9px 14px;
  }

  .brand-text p {
    max-width: 320px;
  }

  .course-picker > span {
    display: none;
  }

  .course-picker select {
    max-width: 170px;
  }
}

@media (max-width: 1040px) {
  .workspace {
    grid-template-columns: 200px minmax(0, 1fr);
  }

  .rightbar {
    display: none;
  }

  .start-screen {
    grid-template-columns: 1fr;
  }

  .start-aside {
    order: 2;
  }
}

@media (max-width: 780px) {
  :global(html),
  :global(body),
  :global(#app) {
    height: auto;
    overflow: auto;
  }

  .lab {
    height: auto;
    min-height: 100vh;
    max-height: none;
    overflow: visible;
  }

  .topbar {
    flex-wrap: wrap;
    height: auto;
    padding: 9px 12px;
  }

  .topbar-actions {
    width: 100%;
    flex-wrap: wrap;
  }

  .brand-text p {
    display: none;
  }

  .workspace {
    display: block;
    overflow: visible;
    padding: 10px;
  }

  .sidebar {
    display: none;
  }

  .main-scroll {
    overflow: visible;
    padding-right: 0;
  }

  .start-scroll {
    overflow: visible;
    padding: 13px;
  }

  .start-hero {
    padding: 21px 17px;
  }

  .start-hero h2 {
    font-size: 23px;
  }

  .feature-grid {
    grid-template-columns: 1fr;
  }

  .wire-layout {
    grid-template-columns: 1fr;
  }

  .step-banner h2 {
    font-size: 17px;
  }

  .quiz-footer,
  .checklist-footer {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
