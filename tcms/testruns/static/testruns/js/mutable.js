import { initializeDateTimePicker } from '../../../../static/js/datetime_picker'
import { jsonRPC } from '../../../../static/js/jsonrpc'
import { escapeHTML, updateSelect } from '../../../../static/js/utils'

const FUNCTIONAL_PHASES = ['UAT 1', 'UAT 2', 'UAT 3']
const TECHNICAL_PHASES = ['SIT 1', 'SIT 2', 'SIT 3']

function syncExecutionPhaseOptions (preferredPhase) {
    const typeSelect = document.getElementById('id_test_type')
    const phaseSelect = document.getElementById('id_execution_phase')
    if (!typeSelect || !phaseSelect) {
        return
    }

    const rawType = (typeSelect.value || 'functional').toLowerCase()
    const isTechnical = rawType.indexOf('tech') !== -1 || rawType.indexOf('sit') !== -1
    const phases = isTechnical ? TECHNICAL_PHASES : FUNCTIONAL_PHASES
    const current = preferredPhase || phaseSelect.value || phaseSelect.dataset.initialPhase || ''

    phaseSelect.innerHTML = ''
    phases.forEach(function (label) {
        const opt = document.createElement('option')
        opt.value = label
        opt.textContent = label
        if (current && current.toUpperCase() === label.toUpperCase()) {
            opt.selected = true
        }
        phaseSelect.appendChild(opt)
    })

    if (!phaseSelect.value && phases.length > 0) {
        phaseSelect.value = phases[0]
    }
}

function loadConfirmedCasesForPlan (planId) {
    const wrap = document.getElementById('cbe-dynamic-plan-cases-wrap')
    const tbody = document.getElementById('cbe-dynamic-plan-cases-body')
    const countBadge = document.getElementById('cbe-dynamic-plan-cases-count')
    if (!wrap || !tbody) {
        return
    }
    tbody.innerHTML = ''
    if (!planId) {
        wrap.style.display = 'none'
        if (countBadge) countBadge.textContent = '0'
        return
    }

    jsonRPC('TestCase.filter', { plan: planId, case_status__is_confirmed: true }, function (cases) {
        tbody.innerHTML = ''
        if (!cases || cases.length === 0) {
            wrap.style.display = 'none'
            if (countBadge) countBadge.textContent = '0'
            return
        }
        cases.forEach(function (tc) {
            const tr = document.createElement('tr')
            const code = tc.case_code || ('TC-' + tc.id)
            tr.innerHTML =
                '<td><input type="checkbox" name="case" value="' + escapeHTML(String(tc.id)) + '" checked></td>' +
                '<td><span class="cts-code-chip">' + escapeHTML(code) + '</span></td>' +
                '<td>' + escapeHTML(tc.summary || '') + '</td>' +
                '<td>' + escapeHTML(tc.category__name || '-') + '</td>'
            tbody.appendChild(tr)
        })
        if (countBadge) countBadge.textContent = String(cases.length)
        wrap.style.display = ''
    })
}

export function pageTestrunsMutableReadyHandler () {
    initializeDateTimePicker('#id_planned_start')
    initializeDateTimePicker('#id_planned_stop')

    const runCodeInput = document.getElementById('id_run_code')
    const runCodeBadge = document.getElementById('cbe-run-code-badge')
    if (runCodeInput && runCodeBadge && runCodeInput.value) {
        runCodeBadge.textContent = runCodeInput.value
    }

    syncExecutionPhaseOptions()

    const typeSelect = document.getElementById('id_test_type')
    if (typeSelect) {
        typeSelect.addEventListener('change', function () {
            syncExecutionPhaseOptions()
        })
    }

    $('#add_id_product').click(function () {
        return showRelatedObjectPopup(this)
    })

    const productEl = document.getElementById('id_product')
    const planEl = document.getElementById('id_test_plan')

    if (productEl) {
        productEl.onchange = () => {
            if (typeof $ !== 'undefined' && $.fn.selectpicker) {
                $('#id_product').selectpicker('refresh')
            }
            const prodId = productEl.value
            if (!planEl) return
            Array.from(planEl.options).forEach(function (opt) {
                if (!opt.value) return
                opt.hidden = Boolean(prodId && opt.dataset.productId && String(opt.dataset.productId) !== String(prodId))
            })
        }
    }

    if (planEl) {
        planEl.onchange = () => {
            const selectedOpt = planEl.options[planEl.selectedIndex]
            if (selectedOpt && selectedOpt.dataset.testType && typeSelect) {
                typeSelect.value = selectedOpt.dataset.testType
                syncExecutionPhaseOptions()
            }

            if (selectedOpt && selectedOpt.dataset.productId && productEl) {
                productEl.value = selectedOpt.dataset.productId
                if (typeof $ !== 'undefined' && $.fn.selectpicker) {
                    $('#id_product').selectpicker('refresh')
                }
            }

            const updateCallback = function (data) {
                updateSelect(data, '#id_build', 'id', 'name')
                const buildEl = document.getElementById('id_build')
                if (buildEl && !buildEl.value && data && data.length > 0) {
                    buildEl.value = String(data[0].id)
                    if (typeof $ !== 'undefined' && $.fn.selectpicker) {
                        $('#id_build').selectpicker('refresh')
                    }
                }
            }

            const planId = planEl.value
            if (planId) {
                jsonRPC('Build.filter', { version__plans: planId, is_active: true }, updateCallback)
                loadConfirmedCasesForPlan(planId)
            } else {
                updateCallback([])
                loadConfirmedCasesForPlan('')
            }
        }

        if (planEl.value) {
            loadConfirmedCasesForPlan(planEl.value)
        }
    }

    const buildEl = document.getElementById('id_build')
    if (buildEl) {
        buildEl.onchange = function () {
            if (typeof $ !== 'undefined' && $.fn.selectpicker) {
                $('#id_build').selectpicker('refresh')
            }
        }
    }

    $('#add_id_build').click(function () {
        return showRelatedObjectPopup(this)
    })
}
