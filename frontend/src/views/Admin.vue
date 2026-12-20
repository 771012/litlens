<template>
  <div class="admin-page">
    <div class="admin-layout">
      <!-- Sidebar -->
      <div class="admin-sidebar">
        <div class="sidebar-header">
          <h2>{{ $t('admin.title') }}</h2>
          <p class="sidebar-subtitle">{{ $t('admin.subtitle') }}</p>
        </div>
        <nav class="sidebar-nav">
          <div
            v-for="tab in tabs"
            :key="tab.key"
            class="nav-item"
            :class="{ active: activeTab === tab.key }"
            @click="activeTab = tab.key"
          >
            <el-icon><component :is="tab.icon" /></el-icon>
            <span>{{ tab.label }}</span>
          </div>
        </nav>
        <div class="sidebar-footer">
          <el-button text @click="goToPublicApp">
            <el-icon><Back /></el-icon>
            {{ $t('admin.backToApp') }}
          </el-button>
        </div>
      </div>

      <!-- Main content -->
      <div class="admin-main">
        <!-- Dashboard Tab -->
        <div v-if="activeTab === 'dashboard'" class="tab-content">
          <h3 class="tab-title">{{ $t('admin.tabDashboard') }}</h3>

          <div class="stats-grid" v-if="stats">
            <div class="stat-card">
              <div class="stat-icon" style="background: #e8f5e9">
                <el-icon :size="24" color="#4caf50"><User /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.users.total }}</span>
                <span class="stat-label">{{ $t('admin.statTotalUsers') }}</span>
              </div>
              <div class="stat-detail">
                {{ $t('admin.active') }} {{ stats.users.active }} · {{ $t('admin.new7d') }} {{ stats.users.recent_7d }}
              </div>
            </div>

            <div class="stat-card">
              <div class="stat-icon" style="background: #e3f2fd">
                <el-icon :size="24" color="#2196f3"><Document /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.papers.total }}</span>
                <span class="stat-label">{{ $t('admin.statTotalPapers') }}</span>
              </div>
              <div class="stat-detail">
                {{ stats.papers.total_size_mb }} MB · {{ $t('admin.new7d') }} {{ stats.papers.recent_7d }}
              </div>
            </div>

            <div class="stat-card">
              <div class="stat-icon" style="background: #fff3e0">
                <el-icon :size="24" color="#ff9800"><Search /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.extractions.total }}</span>
                <span class="stat-label">{{ $t('admin.statExtractions') }}</span>
              </div>
            </div>

            <div class="stat-card">
              <div class="stat-icon" style="background: #f3e5f5">
                <el-icon :size="24" color="#9c27b0"><ChatDotRound /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.chat_sessions.total }}</span>
                <span class="stat-label">{{ $t('admin.statChatSessions') }}</span>
              </div>
            </div>

            <div class="stat-card">
              <div class="stat-icon" style="background: #fce4ec">
                <el-icon :size="24" color="#e91e63"><DataAnalysis /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.comparisons.total }}</span>
                <span class="stat-label">{{ $t('admin.statComparisons') }}</span>
              </div>
            </div>

            <div class="stat-card">
              <div class="stat-icon" style="background: #e0f2f1">
                <el-icon :size="24" color="#009688"><Medal /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ stats.users.admin }}</span>
                <span class="stat-label">{{ $t('admin.statAdmins') }}</span>
              </div>
            </div>
          </div>

          <div class="plan-section" v-if="stats">
            <h4>{{ $t('admin.planDistribution') }}</h4>
            <div class="plan-bars">
              <div v-for="(count, plan) in stats.plan_distribution" :key="plan" class="plan-bar-row">
                <span class="plan-name">{{ planLabel(plan) }}</span>
                <div class="plan-bar-track">
                  <div
                    class="plan-bar-fill"
                    :style="{ width: planBarWidth(count) + '%' }"
                  ></div>
                </div>
                <span class="plan-count">{{ count }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Users Tab -->
        <div v-if="activeTab === 'users'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabUsers') }}</h3>
            <el-input
              v-model="userSearch"
              :placeholder="$t('admin.searchUserPlaceholder')"
              prefix-icon="Search"
              clearable
              style="width: 260px"
              @input="debouncedLoadUsers"
            />
          </div>

          <el-table :data="users" stripe v-loading="loadingUsers" style="width: 100%">
            <el-table-column prop="username" :label="$t('admin.username')" min-width="120">
              <template #default="{ row }">
                <div class="user-cell">
                  <span class="user-name">{{ row.username }}</span>
                  <el-tag v-if="row.is_admin" size="small" type="danger">{{ $t('admin.admin') }}</el-tag>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="email" :label="$t('admin.email')" min-width="180" />
            <el-table-column prop="display_name" :label="$t('admin.displayName')" min-width="100" />
            <el-table-column prop="plan" :label="$t('admin.plan')" width="100">
              <template #default="{ row }">
                <el-tag :type="planTagType(row.plan)" size="small">{{ planLabel(row.plan) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="paper_count" :label="$t('admin.paperCount')" width="80" align="center" />
            <el-table-column :label="$t('admin.status')" width="80" align="center">
              <template #default="{ row }">
                <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
                  {{ row.is_active ? $t('admin.normal') : $t('admin.disabled') }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" :label="$t('admin.registeredAt')" width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.actions')" width="200" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="!row.is_admin"
                  size="small"
                  :type="row.is_active ? 'warning' : 'success'"
                  @click="toggleUserActive(row)"
                >
                  {{ row.is_active ? $t('admin.disabled') : $t('admin.enable') }}
                </el-button>
                <el-dropdown trigger="click" @command="(cmd) => handleUserCommand(cmd, row)">
                  <el-button size="small" type="info">
                    {{ $t('admin.more') }} <el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="promote" v-if="!row.is_admin">
                        {{ $t('admin.promote') }}
                      </el-dropdown-item>
                      <el-dropdown-item command="demote" v-if="row.is_admin && row.id !== currentUser?.id">
                        {{ $t('admin.demote') }}
                      </el-dropdown-item>
                      <el-dropdown-item command="planFree" divided>{{ $t('admin.setFree') }}</el-dropdown-item>
                      <el-dropdown-item command="planPro">{{ $t('admin.setPro') }}</el-dropdown-item>
                      <el-dropdown-item command="planEnterprise">{{ $t('admin.setEnterprise') }}</el-dropdown-item>
                      <el-dropdown-item
                        command="delete"
                        divided
                        v-if="row.id !== currentUser?.id"
                        style="color: #f56c6c"
                      >
                        {{ $t('admin.deleteUser') }}
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- Papers Tab -->
        <div v-if="activeTab === 'papers'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabPapers') }}</h3>
            <el-input
              v-model="paperSearch"
              :placeholder="$t('admin.searchPaperPlaceholder')"
              prefix-icon="Search"
              clearable
              style="width: 280px"
              @input="debouncedLoadPapers"
            />
          </div>

          <el-table :data="papers" stripe v-loading="loadingPapers" style="width: 100%">
            <el-table-column prop="title" :label="$t('admin.title')" min-width="220" show-overflow-tooltip />
            <el-table-column prop="authors" :label="$t('admin.authors')" min-width="140" show-overflow-tooltip />
            <el-table-column prop="year" :label="$t('admin.year')" width="70" align="center" />
            <el-table-column prop="username" :label="$t('admin.owner')" width="120" />
            <el-table-column prop="task_direction" :label="$t('admin.direction')" width="120" show-overflow-tooltip />
            <el-table-column prop="category" :label="$t('admin.category')" width="100" />
            <el-table-column :label="$t('admin.size')" width="90" align="right">
              <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
            </el-table-column>
            <el-table-column prop="upload_time" :label="$t('admin.uploadTime')" width="170">
              <template #default="{ row }">{{ formatDate(row.upload_time) }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.actions')" width="90" fixed="right">
              <template #default="{ row }">
                <el-popconfirm
                  :title="$t('admin.confirmDeletePaper')"
                  :confirm-button-text="$t('admin.delete')"
                  :cancel-button-text="$t('common.cancel')"
                  @confirm="handleDeletePaper(row)"
                >
                  <template #reference>
                    <el-button size="small" type="danger" text>{{ $t('admin.delete') }}</el-button>
                  </template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- Upgrade Requests Tab -->
        <div v-if="activeTab === 'planRequests'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabPlanRequests') }}</h3>
            <el-button size="small" @click="loadPlanRequests()">{{ $t('admin.refresh') }}</el-button>
          </div>
          <el-table :data="planRequests" stripe v-loading="loadingPlanRequests" style="width: 100%">
            <el-table-column prop="username" :label="$t('admin.username')" min-width="120" />
            <el-table-column prop="email" :label="$t('admin.email')" min-width="180" />
            <el-table-column :label="$t('admin.requestedPlan')" width="110" align="center">
              <template #default="{ row }">
                <el-tag :type="planTagType(row.requested_plan)">{{ planLabel(row.requested_plan) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" :label="$t('admin.requestTime')" width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.actions')" width="160" fixed="right">
              <template #default="{ row }">
                <template v-if="row.status === 'pending'">
                  <el-button size="small" type="success" @click="handlePlanRequest(row, 'approved')">{{ $t('admin.approve') }}</el-button>
                  <el-button size="small" type="danger" @click="handlePlanRequest(row, 'rejected')">{{ $t('admin.reject') }}</el-button>
                </template>
                <span v-else>{{ requestStatusLabel(row.status) }}</span>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- Monitor Tab -->
        <div v-if="activeTab === 'monitor'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabMonitor') }}</h3>
            <div class="monitor-controls">
              <el-select v-model="monitorDays" size="small" style="width: 130px" @change="loadMonitorAll">
                <el-option :value="1" :label="'1 ' + $t('admin.day')" />
                <el-option :value="7" :label="'7 ' + $t('admin.days')" />
                <el-option :value="30" :label="'30 ' + $t('admin.days')" />
                <el-option :value="90" :label="'90 ' + $t('admin.days')" />
              </el-select>
              <el-button size="small" @click="loadMonitorAll">
                <el-icon><Refresh /></el-icon>
                {{ $t('admin.refresh') }}
              </el-button>
            </div>
          </div>

          <div v-loading="monitorLoading" class="monitor-loading">
            <template v-if="monitorOverview">
              <div class="monitor-summary">
                <div class="summary-card">
                  <span class="summary-value">{{ monitorTotal }}</span>
                  <span class="summary-label">{{ $t('admin.monitorTotalEvents') }}</span>
                </div>
                <div class="summary-card">
                  <span class="summary-value" :style="{ color: '#f56c6c' }">{{ monitorErrors }}</span>
                  <span class="summary-label">{{ $t('admin.monitorErrors') }}</span>
                </div>
                <div class="summary-card">
                  <span class="summary-value">{{ monitorErrorRate }}</span>
                  <span class="summary-label">{{ $t('admin.monitorErrorRate') }}</span>
                </div>
              </div>

              <h4 class="monitor-section-title">{{ $t('admin.monitorOverview') }}</h4>
              <div class="flow-grid">
                <div v-for="item in monitorOverview" :key="item.flow" class="flow-card">
                  <div class="flow-card-head">
                    <span class="flow-name">{{ flowLabel(item.flow) }}</span>
                    <el-tag v-if="item.error_count > 0" size="small" type="danger">{{ item.error_count }}</el-tag>
                  </div>
                  <div class="flow-value">{{ item.count }}</div>
                  <div class="flow-meta">
                    {{ $t('admin.monitorErrors') }} {{ item.error_count }} · {{ $t('admin.monitorAvg') }} {{ item.avg_duration_ms }}ms
                  </div>
                </div>
                <div v-if="!monitorOverview.length" class="empty-hint">{{ $t('admin.monitorNoData') }}</div>
              </div>

              <h4 class="monitor-section-title">{{ $t('admin.monitorTrend') }}</h4>
              <div class="trend-panel" v-if="monitorTrendMatrix.length">
                <div v-for="row in monitorTrendMatrix" :key="row.flow" class="trend-row">
                  <span class="trend-flow" :title="flowLabel(row.flow)">{{ flowLabel(row.flow) }}</span>
                  <div class="trend-bars">
                    <div
                      v-for="(cell, idx) in row.days"
                      :key="idx"
                      class="trend-bar-wrap"
                      :title="monitorTrendDays[idx] + ': ' + cell.count"
                    >
                      <div class="trend-bar" :style="{ height: barHeight(cell.count, row.max) + '%' }"></div>
                    </div>
                  </div>
                  <span class="trend-total">{{ row.total }}</span>
                </div>
              </div>
              <div v-else class="empty-hint">{{ $t('admin.monitorNoData') }}</div>

              <h4 class="monitor-section-title">{{ $t('admin.monitorEvents') }}</h4>
              <div class="event-filters">
                <el-select
                  v-model="eventFlow"
                  size="small"
                  clearable
                  :placeholder="$t('admin.monitorFlowFilter')"
                  style="width: 170px"
                  @change="loadMonitorEvents"
                >
                  <el-option v-for="(label, key) in monitorFlowLabels" :key="key" :value="key" :label="label" />
                </el-select>
                <el-select
                  v-model="eventStatus"
                  size="small"
                  clearable
                  :placeholder="$t('admin.monitorStatusFilter')"
                  style="width: 140px"
                  @change="loadMonitorEvents"
                >
                  <el-option value="success" :label="$t('admin.statusSuccess')" />
                  <el-option value="error" :label="$t('admin.statusError')" />
                </el-select>
                <el-input
                  v-model="eventKeyword"
                  size="small"
                  clearable
                  :placeholder="$t('admin.monitorKeyword')"
                  style="width: 200px"
                  @keyup.enter="loadMonitorEvents"
                  @clear="loadMonitorEvents"
                />
                <el-select v-model="eventLimit" size="small" style="width: 110px" @change="loadMonitorEvents">
                  <el-option :value="50" label="50" />
                  <el-option :value="200" label="200" />
                  <el-option :value="500" label="500" />
                </el-select>
                <el-button size="small" type="primary" plain @click="loadMonitorEvents">
                  <el-icon><Search /></el-icon>
                  {{ $t('admin.search') }}
                </el-button>
              </div>

              <el-table :data="monitorEvents" stripe v-loading="loadingEvents" size="small" style="width: 100%">
                <el-table-column type="expand">
                  <template #default="{ row }">
                    <div class="event-meta">
                      <div class="event-meta-title">{{ $t('admin.monitorEventMeta') }}</div>
                      <div v-for="(value, key) in eventMeta(row)" :key="key" class="event-meta-row">
                        <span class="event-meta-key">{{ key }}</span>
                        <span class="event-meta-value">{{ value === null || value === '' ? '-' : value }}</span>
                      </div>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('admin.time')" width="165">
                  <template #default="{ row }">{{ formatDate(row.ts) }}</template>
                </el-table-column>
                <el-table-column :label="$t('admin.userId')" width="110">
                  <template #default="{ row }">
                    <span v-if="row.user_id">{{ row.user_id }}</span>
                    <span v-else class="muted">-</span>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('admin.flow')" width="130">
                  <template #default="{ row }">
                    <el-tag size="small" :type="flowTagType(row.flow)">{{ flowLabel(row.flow) }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="action" :label="$t('admin.action')" width="180" show-overflow-tooltip />
                <el-table-column :label="$t('admin.status')" width="90" align="center">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'">
                      {{ row.status === 'success' ? $t('admin.statusSuccess') : $t('admin.statusError') }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('admin.duration')" width="100" align="right">
                  <template #default="{ row }">{{ row.duration_ms }} ms</template>
                </el-table-column>
                <el-table-column prop="detail" :label="$t('admin.detail')" min-width="220" show-overflow-tooltip />
              </el-table>

              <h4 class="monitor-section-title">{{ $t('admin.monitorLlm') }}</h4>
              <div class="monitor-summary">
                <div class="summary-card">
                  <span class="summary-value">{{ monitorLlm.total_calls || 0 }}</span>
                  <span class="summary-label">{{ $t('admin.monitorLlmCalls') }}</span>
                </div>
                <div class="summary-card">
                  <span class="summary-value">{{ (monitorLlm.total_tokens || 0).toLocaleString() }}</span>
                  <span class="summary-label">{{ $t('admin.monitorTokens') }}</span>
                </div>
                <div class="summary-card">
                  <span class="summary-value">${{ (monitorLlm.total_cost || 0).toFixed(4) }}</span>
                  <span class="summary-label">{{ $t('admin.monitorCost') }}</span>
                </div>
              </div>

              <el-table :data="monitorLlm.llm || []" stripe v-loading="loadingLlm" size="small" style="width: 100%">
                <el-table-column :label="$t('admin.flow')" width="150">
                  <template #default="{ row }">
                    <el-tag size="small" :type="flowTagType(row.flow)">{{ flowLabel(row.flow) }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="model" :label="$t('admin.monitorModel')" min-width="140" />
                <el-table-column prop="count" :label="$t('admin.monitorLlmCalls')" width="90" align="center" />
                <el-table-column :label="$t('admin.monitorErrors')" width="90" align="center">
                  <template #default="{ row }">
                    <span :style="{ color: row.error_count > 0 ? '#f56c6c' : '#909399' }">{{ row.error_count }}</span>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('admin.monitorTokens')" width="120" align="right">
                  <template #default="{ row }">{{ (row.total_tokens || 0).toLocaleString() }}</template>
                </el-table-column>
                <el-table-column :label="$t('admin.monitorCost')" width="110" align="right">
                  <template #default="{ row }">${{ (row.total_cost || 0).toFixed(4) }}</template>
                </el-table-column>
                <el-table-column :label="$t('admin.monitorAvg')" width="110" align="right">
                  <template #default="{ row }">
                    {{ row.total_duration_ms ? Math.round(row.total_duration_ms / row.count) : 0 }} ms
                  </template>
                </el-table-column>
              </el-table>
            </template>
          </div>
        </div>

        <!-- Content Feedback Tab -->
        <div v-if="activeTab === 'contentFeedback'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabContentFeedback') }}</h3>
            <div class="cf-controls">
              <el-select v-model="cfModuleFilter" size="small" style="width: 130px" @change="loadContentFeedback">
                <el-option :label="$t('admin.cfAllModules')" value="" />
                <el-option :label="$t('admin.cfModuleComparison')" value="comparison" />
                <el-option :label="$t('admin.cfModuleChat')" value="chat" />
                <el-option :label="$t('admin.cfModuleExtraction')" value="extraction" />
              </el-select>
              <el-select v-model="cfReactionFilter" size="small" style="width: 120px" @change="loadContentFeedback">
                <el-option :label="$t('admin.cfAllReactions')" value="" />
                <el-option :label="$t('admin.cfLike')" value="up" />
                <el-option :label="$t('admin.cfDislike')" value="down" />
              </el-select>
              <el-input
                v-model="cfKeyword"
                :placeholder="$t('admin.cfSearchPlaceholder')"
                clearable
                size="small"
                style="width: 220px"
                @input="debouncedLoadContentFeedback"
              />
              <el-button size="small" @click="loadContentFeedback">
                <el-icon><Refresh /></el-icon>
              </el-button>
            </div>
          </div>

          <div class="cf-stats" v-if="cfStats">
            <div class="stat-card small">
              <div class="stat-icon" style="background: #e8f5e9">
                <el-icon :size="22" color="#4caf50"><ChatLineSquare /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ cfStats.total || 0 }}</span>
                <span class="stat-label">{{ $t('admin.cfTotal') }}</span>
              </div>
            </div>
            <div class="stat-card small">
              <div class="stat-icon" style="background: #e8f5e9">
                <el-icon :size="22" color="#67c23a"><CaretTop /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value" style="color: #67c23a">{{ cfStats.up || 0 }}</span>
                <span class="stat-label">{{ $t('admin.cfUp') }}</span>
              </div>
            </div>
            <div class="stat-card small">
              <div class="stat-icon" style="background: #fce4ec">
                <el-icon :size="22" color="#f56c6c"><CaretBottom /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value" style="color: #f56c6c">{{ cfStats.down || 0 }}</span>
                <span class="stat-label">{{ $t('admin.cfDown') }}</span>
              </div>
            </div>
          </div>

          <el-table :data="cfList" stripe v-loading="loadingCf" size="small" style="width: 100%">
            <el-table-column :label="$t('admin.cfUser')" min-width="120">
              <template #default="{ row }">{{ row.username || row.user_id }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.cfModule')" width="110">
              <template #default="{ row }">{{ moduleLabel(row.module) }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.cfReaction')" width="80" align="center">
              <template #default="{ row }">
                <el-tag :type="row.reaction === 'up' ? 'success' : 'danger'" size="small">
                  {{ row.reaction === 'up' ? $t('admin.cfLike') : $t('admin.cfDislike') }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="target_id" :label="$t('admin.cfTarget')" min-width="130" show-overflow-tooltip />
            <el-table-column :label="$t('admin.cfText')" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.feedback_text">{{ row.feedback_text }}</span>
                <span v-else class="cf-empty">—</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('admin.cfTime')" width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
          </el-table>

          <el-empty v-if="cfList.length === 0 && !loadingCf" :description="$t('admin.cfNoData')" :image-size="40" />
        </div>

        <!-- Refund Ledger Tab (read-only) -->
        <div v-if="activeTab === 'refunds'" class="tab-content">
          <div class="tab-header">
            <h3 class="tab-title">{{ $t('admin.tabRefunds') }}</h3>
            <div class="cf-controls">
              <el-select v-model="refundStatusFilter" size="small" style="width: 130px" @change="loadRefunds">
                <el-option :label="$t('admin.refundAllStatus')" value="" />
                <el-option :label="$t('admin.refundStatusSUCCESS')" value="SUCCESS" />
                <el-option :label="$t('admin.refundStatusPROCESSING')" value="PROCESSING" />
                <el-option :label="$t('admin.refundStatusABNORMAL')" value="ABNORMAL" />
                <el-option :label="$t('admin.refundStatusCLOSED')" value="CLOSED" />
              </el-select>
              <el-input
                v-model="refundKeyword"
                :placeholder="$t('admin.refundSearchPlaceholder')"
                clearable
                size="small"
                style="width: 240px"
                @input="debouncedLoadRefunds"
              />
              <el-button size="small" @click="loadRefunds">
                <el-icon><Refresh /></el-icon>
              </el-button>
            </div>
          </div>

          <div class="cf-stats" v-if="refundSummary">
            <div class="stat-card small">
              <div class="stat-icon" style="background: #e8f5e9">
                <el-icon :size="22" color="#4caf50"><Tickets /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value">{{ refundSummary.total || 0 }}</span>
                <span class="stat-label">{{ $t('admin.refundTotal') }}</span>
              </div>
            </div>
            <div class="stat-card small">
              <div class="stat-icon" style="background: #e8f5e9">
                <el-icon :size="22" color="#67c23a"><Money /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value" style="color: #67c23a">{{ yuan(refundSummary.success_fen) }}</span>
                <span class="stat-label">{{ $t('admin.refundSuccessAmount') }}</span>
              </div>
            </div>
            <div class="stat-card small">
              <div class="stat-icon" style="background: #fff8e1">
                <el-icon :size="22" color="#e6a23c"><Loading /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value" style="color: #e6a23c">{{ refundSummary.processing_count || 0 }}</span>
                <span class="stat-label">{{ $t('admin.refundProcessing') }}</span>
              </div>
            </div>
            <div class="stat-card small">
              <div class="stat-icon" style="background: #fce4ec">
                <el-icon :size="22" color="#f56c6c"><WarningFilled /></el-icon>
              </div>
              <div class="stat-info">
                <span class="stat-value" style="color: #f56c6c">{{ refundSummary.abnormal_count || 0 }}</span>
                <span class="stat-label">{{ $t('admin.refundAbnormal') }}</span>
              </div>
            </div>
          </div>

          <el-table :data="refundList" stripe v-loading="loadingRefunds" size="small" style="width: 100%">
            <el-table-column :label="$t('admin.username')" min-width="110">
              <template #default="{ row }">{{ row.username || row.user_id }}</template>
            </el-table-column>
            <el-table-column prop="email" :label="$t('admin.email')" min-width="170" show-overflow-tooltip />
            <el-table-column prop="out_trade_no" :label="$t('admin.refundOrderNo')" min-width="170" show-overflow-tooltip />
            <el-table-column prop="out_refund_no" :label="$t('admin.refundNo')" min-width="170" show-overflow-tooltip />
            <el-table-column :label="$t('admin.refundAmount')" width="100" align="right">
              <template #default="{ row }">{{ yuan(row.refund_fen) }}</template>
            </el-table-column>
            <el-table-column :label="$t('admin.refundChannel')" width="90" align="center">
              <template #default="{ row }">
                {{ row.channel === 'alipay' ? $t('payment.channelAlipay') : $t('payment.channelWechat') }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('admin.refundStatusLabel')" width="100" align="center">
              <template #default="{ row }">
                <el-tag :type="refundTagType(row.status)" size="small">{{ refundStatusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column :label="$t('admin.refundReason')" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">
                <span v-if="row.reason">{{ row.reason }}</span>
                <span v-else class="cf-empty">—</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('admin.refundTime')" width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
          </el-table>

          <el-empty v-if="refundList.length === 0 && !loadingRefunds" :description="$t('admin.refundNoData')" :image-size="40" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  DataBoard, User, Document, Search, ChatDotRound, DataAnalysis,
  Medal, Back, ArrowDown, Monitor, Refresh, ChatLineSquare,
} from '@element-plus/icons-vue'
import { adminApi } from '../api/admin'
import { authApi } from '../api/auth'
import { useI18n } from 'vue-i18n'
import { getLocale } from '../i18n'

const { t } = useI18n()

const currentUser = ref(authApi.getUser())
const publicAppUrl = import.meta.env.VITE_PUBLIC_APP_URL || '/'
function goToPublicApp() {
  window.open(publicAppUrl, '_blank', 'noopener')
}

const tabs = computed(() => [
  { key: 'dashboard', label: t('admin.tabDashboard'), icon: 'DataBoard' },
  { key: 'users', label: t('admin.tabUsers'), icon: 'User' },
  { key: 'papers', label: t('admin.tabPapers'), icon: 'Document' },
  { key: 'planRequests', label: t('admin.tabPlanRequests'), icon: 'Medal' },
  { key: 'refunds', label: t('admin.tabRefunds'), icon: 'Tickets' },
  { key: 'monitor', label: t('admin.tabMonitor'), icon: 'Monitor' },
  { key: 'contentFeedback', label: t('admin.tabContentFeedback'), icon: 'ChatLineSquare' },
])
const activeTab = ref('dashboard')

// Dashboard
const stats = ref(null)

// Users
const users = ref([])
const userSearch = ref('')
const loadingUsers = ref(false)
let userDebounceTimer = null

// Papers
const papers = ref([])
const paperSearch = ref('')
const loadingPapers = ref(false)
let paperDebounceTimer = null

// Upgrade requests
const planRequests = ref([])
const loadingPlanRequests = ref(false)

// Load dashboard
async function loadDashboard() {
  try {
    stats.value = await adminApi.getDashboard()
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgLoadDashboardFailed'))
  }
}

// Load users
async function loadUsers() {
  loadingUsers.value = true
  try {
    const result = await adminApi.getUsers(userSearch.value)
    users.value = result.users || []
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgLoadUsersFailed'))
  } finally {
    loadingUsers.value = false
  }
}

function debouncedLoadUsers() {
  clearTimeout(userDebounceTimer)
  userDebounceTimer = setTimeout(loadUsers, 400)
}

// Load papers
async function loadPapers() {
  loadingPapers.value = true
  try {
    const result = await adminApi.getPapers(paperSearch.value)
    papers.value = result.papers || []
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgLoadPapersFailed'))
  } finally {
    loadingPapers.value = false
  }
}

function debouncedLoadPapers() {
  clearTimeout(paperDebounceTimer)
  paperDebounceTimer = setTimeout(loadPapers, 400)
}

// User actions
async function toggleUserActive(user) {
  try {
    await adminApi.updateUser(user.id, { is_active: user.is_active ? 0 : 1 })
    ElMessage.success(user.is_active ? t('admin.msgUserDisabled') : t('admin.msgUserEnabled'))
    loadUsers()
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgOperationFailed'))
  }
}

async function handleUserCommand(cmd, user) {
  try {
    if (cmd === 'promote') {
      await adminApi.updateUser(user.id, { is_admin: 1 })
      ElMessage.success(t('admin.msgPromoted'))
    } else if (cmd === 'demote') {
      await adminApi.updateUser(user.id, { is_admin: 0 })
      ElMessage.success(t('admin.msgDemoted'))
    } else if (cmd === 'planFree') {
      await adminApi.updateUser(user.id, { plan: 'free' })
      ElMessage.success(t('admin.msgPlanFree'))
    } else if (cmd === 'planPro') {
      await adminApi.updateUser(user.id, { plan: 'pro' })
      ElMessage.success(t('admin.msgPlanPro'))
    } else if (cmd === 'planEnterprise') {
      await adminApi.updateUser(user.id, { plan: 'enterprise' })
      ElMessage.success(t('admin.msgPlanEnterprise'))
    } else if (cmd === 'delete') {
      await ElMessageBox.confirm(
        t('admin.confirmDeleteUser', { username: user.username }),
        t('admin.deleteUser'),
        { confirmButtonText: t('admin.confirmDelete'), cancelButtonText: t('common.cancel'), type: 'warning' }
      )
      await adminApi.deleteUser(user.id)
      ElMessage.success(t('admin.msgUserDeleted'))
    }
    loadUsers()
    loadDashboard()
  } catch (error) {
    if (error !== 'cancel' && error?.message !== 'cancel') {
      ElMessage.error(error.message || t('admin.msgOperationFailed'))
    }
  }
}

// Paper actions
async function handleDeletePaper(paper) {
  try {
    await adminApi.deletePaper(paper.id)
    ElMessage.success(t('admin.msgPaperDeleted'))
    loadPapers()
    loadDashboard()
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgDeleteFailed'))
  }
}

// Upgrade request actions
async function loadPlanRequests() {
  loadingPlanRequests.value = true
  try {
    const result = await adminApi.listPlanRequests('pending')
    planRequests.value = result.requests || []
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgLoadRequestsFailed'))
  } finally {
    loadingPlanRequests.value = false
  }
}

function requestStatusLabel(status) {
  return { pending: t('admin.statusPending'), approved: t('admin.statusApproved'), rejected: t('admin.statusRejected') }[status] || status
}

async function handlePlanRequest(req, status) {
  try {
    if (status === 'approved') {
      await ElMessageBox.confirm(
        t('admin.confirmApprove', { username: req.username, plan: planLabel(req.requested_plan) }),
        t('admin.confirmApproveTitle'),
        { confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel'), type: 'warning' }
      )
    }
    await adminApi.handlePlanRequest(req.id, status)
    ElMessage.success(status === 'approved' ? t('admin.msgApproved') : t('admin.msgRejected'))
    loadPlanRequests()
  } catch (error) {
    if (error !== 'cancel' && error?.message !== 'cancel') {
      ElMessage.error(error.message || t('admin.msgOperationFailed'))
    }
  }
}

// Monitor
const monitorOverview = ref(null)
const monitorFlowLabels = ref({})
const monitorTotal = ref(0)
const monitorErrors = ref(0)
const monitorDays = ref(1)
const monitorTrend = ref([])
const monitorTrendDays = ref([])
const monitorTrendMatrix = ref([])
const monitorLlm = ref({ llm: [], total_calls: 0, total_tokens: 0, total_cost: 0 })
const monitorLoading = ref(false)
const monitorEvents = ref([])
const loadingEvents = ref(false)
const loadingLlm = ref(false)
const eventFlow = ref('')
const eventStatus = ref('')
const eventKeyword = ref('')
const eventLimit = ref(200)

const eventMeta = (row) => {
  const parsed = parseMetaJson(row.meta_json)
  return parsed || {}
}

const parseMetaJson = (raw) => {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed === 'object' && Object.keys(parsed).length) return parsed
  } catch (error) {
    return null
  }
  return null
}

const monitorErrorRate = computed(() => {
  if (!monitorTotal.value) return '0.00%'
  return ((monitorErrors.value / monitorTotal.value) * 100).toFixed(2) + '%'
})

async function loadMonitorAll() {
  monitorLoading.value = true
  try {
    const overview = await adminApi.getMonitorOverview(monitorDays.value)
    const trend = await adminApi.getMonitorTrend(Math.max(monitorDays.value, 14))
    const llm = await adminApi.getMonitorLlm(monitorDays.value)
    monitorOverview.value = overview.overview || []
    monitorFlowLabels.value = overview.flows || {}
    monitorTotal.value = overview.total || 0
    monitorErrors.value = overview.total_errors || 0
    monitorTrend.value = trend.trend || []
    monitorLlm.value = llm
    buildTrendMatrix()
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgMonitorFailed'))
  } finally {
    monitorLoading.value = false
  }
}

function buildTrendMatrix() {
  const days = [...new Set(monitorTrend.value.map((row) => row.day))].sort()
  monitorTrendDays.value = days.map((d) => d.slice(5))
  const byFlow = {}
  monitorTrend.value.forEach((row) => {
    if (!byFlow[row.flow]) byFlow[row.flow] = {}
    byFlow[row.flow][row.day] = row.count
  })
  monitorTrendMatrix.value = Object.entries(byFlow).map(([flow, counts]) => {
    const dayCells = days.map((d) => ({ count: counts[d] || 0 }))
    const max = Math.max(...dayCells.map((c) => c.count), 1)
    const total = dayCells.reduce((sum, c) => sum + c.count, 0)
    return { flow, days: dayCells, max, total }
  }).sort((a, b) => b.total - a.total)
}

function barHeight(count, max) {
  if (!count) return 2
  return Math.max(12, Math.round((count / max) * 100))
}

async function loadMonitorEvents() {
  loadingEvents.value = true
  try {
    const result = await adminApi.getMonitorEvents({
      limit: eventLimit.value,
      flow: eventFlow.value || '',
      status: eventStatus.value || '',
      keyword: eventKeyword.value || '',
    })
    monitorEvents.value = result.events || []
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgMonitorFailed'))
  } finally {
    loadingEvents.value = false
  }
}

function flowLabel(flow) {
  return monitorFlowLabels.value[flow] || flow
}

function flowTagType(flow) {
  const types = {
    auth: 'primary', library: 'success', extraction: 'warning', chat: 'info',
    comparison: 'danger', eval: 'warning', payment: 'success', feedback: 'info',
    plan_request: 'danger', admin: 'primary', llm: 'danger', email: 'info',
    vector: 'success', database: 'warning',
  }
  return types[flow] || 'info'
}

// Content Feedback
const cfList = ref([])
const cfStats = ref(null)
const loadingCf = ref(false)
const cfModuleFilter = ref('')
const cfReactionFilter = ref('')
const cfKeyword = ref('')
let cfDebounceTimer = null

async function loadContentFeedback() {
  loadingCf.value = true
  try {
    const result = await adminApi.getContentFeedback({
      module: cfModuleFilter.value || '',
      reaction: cfReactionFilter.value || '',
      keyword: cfKeyword.value || '',
      limit: 200,
      offset: 0,
    })
    cfList.value = result.feedback || []
    cfStats.value = await adminApi.getContentFeedbackStats()
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgMonitorFailed'))
  } finally {
    loadingCf.value = false
  }
}

function debouncedLoadContentFeedback() {
  clearTimeout(cfDebounceTimer)
  cfDebounceTimer = setTimeout(loadContentFeedback, 400)
}

function moduleLabel(module) {
  return {
    comparison: t('admin.cfModuleComparison'),
    chat: t('admin.cfModuleChat'),
    extraction: t('admin.cfModuleExtraction'),
  }[module] || module
}

// Refund ledger (read-only)
const refundList = ref([])
const refundSummary = ref(null)
const loadingRefunds = ref(false)
const refundStatusFilter = ref('')
const refundKeyword = ref('')
let refundDebounceTimer = null

async function loadRefunds() {
  loadingRefunds.value = true
  try {
    const result = await adminApi.getRefunds({
      status: refundStatusFilter.value || '',
      keyword: refundKeyword.value || '',
      limit: 200,
    })
    refundList.value = result.refunds || []
    refundSummary.value = result.summary || null
  } catch (error) {
    ElMessage.error(error.message || t('admin.msgRefundFailed'))
  } finally {
    loadingRefunds.value = false
  }
}

function debouncedLoadRefunds() {
  clearTimeout(refundDebounceTimer)
  refundDebounceTimer = setTimeout(loadRefunds, 400)
}

function yuan(fen) {
  return `¥${((fen || 0) / 100).toFixed(2)}`
}

function refundStatusLabel(status) {
  return {
    SUCCESS: t('admin.refundStatusSUCCESS'),
    PROCESSING: t('admin.refundStatusPROCESSING'),
    ABNORMAL: t('admin.refundStatusABNORMAL'),
    CLOSED: t('admin.refundStatusCLOSED'),
  }[status] || status
}

function refundTagType(status) {
  return { SUCCESS: 'success', PROCESSING: 'warning', ABNORMAL: 'danger', CLOSED: 'info' }[status] || 'info'
}

// Helpers
function planLabel(plan) {
  return { free: t('admin.planFree'), pro: t('admin.planPro'), enterprise: t('admin.planEnterprise') }[plan] || plan
}

function planTagType(plan) {
  return { free: 'info', pro: 'warning', enterprise: 'danger' }[plan] || 'info'
}

function planBarWidth(count) {
  if (!stats.value) return 0
  const max = Math.max(...Object.values(stats.value.plan_distribution || {}), 1)
  return (count / max) * 100
}

function formatDate(dateStr) {
  if (!dateStr) return ''
  const d = new Date(dateStr)
  return d.toLocaleString(getLocale() === 'zh' ? 'zh-CN' : 'en-US', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function formatSize(bytes) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1048576).toFixed(1) + ' MB'
}

onMounted(() => {
  loadDashboard()
  loadUsers()
  loadPapers()
  loadPlanRequests()
  loadRefunds()
  loadMonitorAll()
  loadMonitorEvents()
  loadContentFeedback()
})
</script>

<style scoped>
.admin-page {
  min-height: 100vh;
  background: var(--warm-bg, #F8F7F4);
}

.admin-layout {
  display: flex;
  min-height: 100vh;
}

/* Sidebar */
.admin-sidebar {
  width: 240px;
  background: var(--ink, #1A1C24);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
}

.sidebar-header {
  padding: 28px 24px 20px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.sidebar-header h2 {
  font-family: 'Noto Serif SC', serif;
  font-size: 18px;
  font-weight: 700;
  color: #F0EEEA;
  margin: 0;
}

.sidebar-subtitle {
  color: #6B6E78;
  font-size: 12px;
  margin: 6px 0 0;
}

.sidebar-nav {
  flex: 1;
  padding: 16px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 8px;
  cursor: pointer;
  color: #8B8E98;
  font-size: 14px;
  transition: all 0.2s;
}

.nav-item:hover {
  background: rgba(255, 255, 255, 0.06);
  color: #C8C5BF;
}

.nav-item.active {
  background: rgba(212, 145, 94, 0.15);
  color: var(--amber, #D4915E);
}

.sidebar-footer {
  padding: 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.sidebar-footer .el-button {
  color: #8B8E98;
}

/* Main */
.admin-main {
  flex: 1;
  padding: 32px 40px;
  overflow-y: auto;
}

.cf-controls {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}

.cf-stats {
  display: flex;
  gap: 16px;
  margin: 16px 0 20px;
}

.cf-stats .stat-card.small {
  min-width: 150px;
}

.cf-empty {
  color: #c0c4cc;
}

.tab-content {
  animation: fadeIn 0.2s ease;
}

@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

.tab-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 24px;
}

.tab-title {
  font-family: 'Noto Serif SC', serif;
  font-size: 20px;
  font-weight: 700;
  color: var(--ink, #1A1C24);
  margin: 0 0 24px;
}

.tab-header .tab-title {
  margin: 0;
}

/* Stats grid */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 32px;
}

.stat-card {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
  transition: box-shadow 0.2s;
}

.stat-card:hover {
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
}

.stat-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.stat-info {
  display: flex;
  flex-direction: column;
}

.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: var(--ink, #1A1C24);
  line-height: 1.2;
}

.stat-label {
  font-size: 13px;
  color: var(--slate, #6B6E78);
}

.stat-detail {
  width: 100%;
  font-size: 12px;
  color: #999;
  padding-top: 4px;
  border-top: 1px solid #f0f0f0;
  margin-top: 2px;
}

/* Plan section */
.plan-section {
  background: #fff;
  border-radius: 12px;
  padding: 24px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}

.plan-section h4 {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink, #1A1C24);
  margin: 0 0 16px;
}

.plan-bars {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.plan-bar-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.plan-name {
  width: 80px;
  font-size: 13px;
  color: var(--slate, #6B6E78);
  flex-shrink: 0;
}

.plan-bar-track {
  flex: 1;
  height: 24px;
  background: #f5f5f5;
  border-radius: 6px;
  overflow: hidden;
}

.plan-bar-fill {
  height: 100%;
  background: linear-gradient(90deg, var(--amber, #D4915E), #E8A97E);
  border-radius: 6px;
  transition: width 0.6s ease;
  min-width: 4px;
}

.plan-count {
  width: 40px;
  text-align: right;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink, #1A1C24);
}

/* User cell */
.user-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-name {
  font-weight: 500;
}

/* Monitor tab */
.monitor-controls {
  display: flex;
  align-items: center;
  gap: 10px;
}

.monitor-loading {
  min-height: 200px;
}

.monitor-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 8px;
}

.summary-card {
  flex: 1;
  min-width: 150px;
  background: #fff;
  border-radius: 12px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}

.summary-value {
  font-size: 26px;
  font-weight: 700;
  color: var(--ink, #1A1C24);
  line-height: 1.2;
}

.summary-label {
  font-size: 13px;
  color: var(--slate, #6B6E78);
}

.monitor-section-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink, #1A1C24);
  margin: 28px 0 14px;
}

.flow-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 14px;
}

.flow-card {
  background: #fff;
  border-radius: 12px;
  padding: 16px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
  transition: box-shadow 0.2s;
}

.flow-card:hover {
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
}

.flow-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.flow-name {
  font-size: 13px;
  color: var(--slate, #6B6E78);
}

.flow-value {
  font-size: 24px;
  font-weight: 700;
  color: var(--ink, #1A1C24);
  line-height: 1.2;
}

.flow-meta {
  font-size: 12px;
  color: #999;
  margin-top: 6px;
}

.trend-panel {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.trend-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.trend-flow {
  width: 110px;
  font-size: 13px;
  color: var(--slate, #6B6E78);
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trend-bars {
  flex: 1;
  display: flex;
  align-items: flex-end;
  gap: 3px;
  height: 48px;
}

.trend-bar-wrap {
  flex: 1;
  height: 100%;
  display: flex;
  align-items: flex-end;
  cursor: default;
}

.trend-bar {
  width: 100%;
  min-height: 2px;
  background: linear-gradient(180deg, var(--amber, #D4915E), #E8A97E);
  border-radius: 2px 2px 0 0;
  transition: height 0.4s ease;
}

.trend-total {
  width: 44px;
  text-align: right;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink, #1A1C24);
  flex-shrink: 0;
}

.event-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}

.empty-hint {
  color: #999;
  font-size: 13px;
  padding: 20px 0;
  text-align: center;
}

.muted {
  color: #bbb;
}

/* Responsive */
@media (max-width: 1100px) {
  .stats-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (max-width: 768px) {
  .admin-layout {
    flex-direction: column;
  }
  .admin-sidebar {
    width: 100%;
    flex-direction: row;
    overflow-x: auto;
  }
  .sidebar-header {
    padding: 16px;
    border-bottom: none;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
  }
  .sidebar-nav {
    flex-direction: row;
    padding: 8px;
  }
  .sidebar-footer {
    display: none;
  }
  .admin-main {
    padding: 20px;
  }
  .stats-grid {
    grid-template-columns: 1fr;
  }
}

.event-meta {
  padding: 4px 8px 8px;
  font-size: 12px;
}
.event-meta-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.event-meta-row {
  display: flex;
  gap: 8px;
  line-height: 1.6;
}
.event-meta-key {
  width: 110px;
  flex: none;
  color: var(--el-text-color-secondary);
}
.event-meta-value {
  word-break: break-all;
}
</style>
