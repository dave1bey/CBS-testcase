import { initCbeTestTypeControls, updateCategorySelectFromProduct } from '../../../../static/js/utils'
import { testCaseSummaryAutoComplete } from '../../../../static/js/jsonrpc'

// Ensure CBE Case controls initialize even if Grappelli overrides jQuery plugins later
if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initCbeCaseEntryControls)
    } else {
        initCbeCaseEntryControls()
    }
}

export function pageTestcasesMutableReadyHandler () {
    initCbeCaseEntryControls()

    if ($('#id_template').length) {
        $('#id_template').change(function () {
            if (window.markdownEditor && window.markdownEditor.codemirror) {
                window.markdownEditor.codemirror.setValue($(this).val())
            }
        })
    }

    $('#add_id_template').click(function () {
        return showRelatedObjectPopup(this)
    })

    if ($('#id_category').length && $('#add_id_category').length && $('#id_category').find('option').length === 0) {
        populateProductCategory()
    }

    $('#add_id_product').click(function () {
        return showRelatedObjectPopup(this)
    })

    $('#add_id_category').click(function () {
        return showRelatedObjectPopup(this)
    })

    const productEl = document.getElementById('id_product')
    if (productEl) {
        productEl.onchange = function () {
            if ($('#id_product').selectpicker) {
                $('#id_product').selectpicker('refresh')
            }
            populateProductCategory()
        }
    }

    const categoryEl = document.getElementById('id_category')
    if (categoryEl) {
        categoryEl.onchange = function () {
            if ($('#id_category').selectpicker) {
                $('#id_category').selectpicker('refresh')
            }
        }
    }

    if ($.fn && typeof $.fn.durationPicker === 'function' && $('.duration-picker').length) {
        $('.duration-picker').durationPicker({
            translations: {
                day: $('html').data('trans-day'),
                days: $('html').data('trans-days'),
                hour: $('html').data('trans-hour'),
                hours: $('html').data('trans-hours'),
                minute: $('html').data('trans-minute'),
                minutes: $('html').data('trans-minutes'),
                second: $('html').data('trans-second'),
                seconds: $('html').data('trans-seconds')
            },
            showDays: true,
            showHours: true,
            showMinutes: true,
            showSeconds: true
        })
    }

    try {
        if ($('#id_summary').length) {
            testCaseSummaryAutoComplete('#id_summary')
        }
    } catch (_err) {}
}

function initCbeCaseEntryControls () {
    const formEl = document.getElementById('cbe-testcase-form')
    if (!formEl || formEl.dataset.cbeInit === '1') return
    formEl.dataset.cbeInit = '1'

    const isEditing = formEl.dataset.isEditing === '1'
    const origDept = formEl.dataset.origDept || 'retail_banking'
    const origCode = formEl.dataset.origCode || ''
    const nextCodeUrl = formEl.dataset.nextCodeUrl || '/cases/next-code/'
    const registerAppUrl = formEl.dataset.registerAppUrl || '/cases/register-application/'

    const idInput = document.getElementById('id_test_plan_id')
    const planSelect = document.getElementById('id_from_plan')
    const deptSelect = document.getElementById('id_department')
    const codeInput = document.getElementById('id_case_code')
    const codeHint = document.getElementById('cbe-id-status-hint')
    const planBanner = document.getElementById('cbe-plan-fetch-banner')
    const planText = document.getElementById('cbe-fetched-plan-text')
    const sevSelect = document.getElementById('id_risk_level')
    const sevPreview = document.getElementById('cbe-sev-preview')
    const sevText = document.getElementById('cbe-sev-text')
    const roleInput = document.getElementById('id_role')

    const appSelect = document.getElementById('id_application_name')
    const addAppToggle = document.getElementById('cbe-add-app-toggle')
    const newAppCreator = document.getElementById('cbe-new-app-creator')
    const newAppInput = document.getElementById('cbe-new-app-input')
    const saveAppBtn = document.getElementById('cbe-save-app-btn')
    const cancelAppBtn = document.getElementById('cbe-cancel-app-btn')
    const appRegisterStatus = document.getElementById('cbe-app-register-status')

    const planAlert = document.getElementById('cbe-plan-required-alert')
    const tiles = document.querySelectorAll('.cbe-dept-tile')

    let userTouchedDept = false
    let lastValidApp = appSelect && appSelect.value !== '__add_new__' ? (appSelect.value || '') : ''

    const deptPrefixes = {
        retail_banking: 'CBE-RBB',
        finance_treasury: 'CBE-FIN',
        credit: 'CBE-CR',
        international_banking: 'CBE-IBD'
    }

    function normalizePlanId (raw) {
        return String(raw || '').trim().replace(/^tp[-:\s]*/i, '').split(':')[0].trim()
    }

    function hasDeptPrefix (code) {
        return /^CBE-(RBB|FIN|CR|IBD)-\d+$/i.test(String(code || '').trim())
    }

    function matchesDeptPrefix (code, dept) {
        const prefix = deptPrefixes[dept] || 'CBE-RBB'
        return new RegExp('^' + prefix + '-\\d+$', 'i').test(String(code || '').trim())
    }

    function syncDeptTiles () {
        const current = deptSelect ? deptSelect.value : 'retail_banking'
        tiles.forEach((tile) => {
            tile.classList.toggle('is-active', tile.getAttribute('data-dept') === current)
        })
    }

    function syncSeverityBadge () {
        if (!sevSelect || !sevPreview || !sevText) return
        const val = sevSelect.value || 'medium'
        const opt = sevSelect.options[sevSelect.selectedIndex]
        const label = opt ? opt.text : val
        sevPreview.className = 'cbe-sev-badge cbe-sev-' + val
        sevText.textContent = label
    }

    function clearPlanAlert () {
        if (planAlert) {
            planAlert.style.display = 'none'
            planAlert.textContent = ''
        }
    }

    function fetchSystemState (autoDept) {
        const planId = normalizePlanId((idInput && idInput.value) || (planSelect && planSelect.value))
        const dept = deptSelect ? deptSelect.value : 'retail_banking'
        const qs = `?department=${encodeURIComponent(dept)}&plan_id=${encodeURIComponent(planId)}&auto_dept=${autoDept ? '1' : '0'}`

        if (codeInput && (!isEditing || hasDeptPrefix(origCode) || !origCode)) {
            if (isEditing && dept === origDept && origCode && matchesDeptPrefix(origCode, dept)) {
                codeInput.value = origCode
            } else if (!matchesDeptPrefix(codeInput.value, dept)) {
                codeInput.value = `${deptPrefixes[dept] || 'CBE-RBB'}-...`
            }
        }

        fetch(nextCodeUrl + qs, { credentials: 'same-origin' })
            .then((resp) => (resp.ok ? resp.json() : null))
            .then((data) => {
                if (!data) return
                if (autoDept && data.department && deptSelect && !isEditing) {
                    deptSelect.value = data.department
                    syncDeptTiles()
                }
                if (codeInput && data.next_case_code) {
                    if (!isEditing) {
                        codeInput.value = data.next_case_code
                    } else if (data.department === origDept && origCode && matchesDeptPrefix(origCode, data.department)) {
                        codeInput.value = origCode
                    } else if (hasDeptPrefix(origCode) || !origCode || !matchesDeptPrefix(codeInput.value, data.department)) {
                        codeInput.value = data.next_case_code
                    }
                }
                if (codeHint) {
                    codeHint.textContent = `Prefix ${data.prefix} — Only valid for ${data.department_label}`
                }
                if (planBanner && planText) {
                    if (data.plan) {
                        planBanner.style.display = 'flex'
                        planText.textContent = `${data.plan.code} — ${data.plan.name} • Existing Cases: ${data.plan.case_count}`
                    } else if (planId) {
                        planBanner.style.display = 'flex'
                        planText.textContent = `No Project Name found for ID '${planId}'. Please verify ID or select from dropdown.`
                    } else {
                        planBanner.style.display = 'none'
                    }
                }
            })
            .catch(() => {})
    }

    formEl.addEventListener('submit', (e) => {
        const typedPlan = idInput ? idInput.value.trim() : ''
        const chosenPlan = planSelect ? planSelect.value.trim() : ''
        if (!typedPlan && !chosenPlan) {
            e.preventDefault()
            if (planAlert) {
                planAlert.textContent = 'Project Name is required. Please enter a Project ID or select a Project Name from the dropdown.'
                planAlert.style.display = 'block'
            }
            if (planSelect) {
                planSelect.focus()
            } else if (idInput) {
                idInput.focus()
            }
            return false
        }
        if (appSelect && appSelect.value === '__add_new__') {
            appSelect.value = lastValidApp || ''
        }
        clearPlanAlert()
    })

    if (planSelect) {
        planSelect.addEventListener('change', () => {
            clearPlanAlert()
            if (idInput) idInput.value = planSelect.value || ''
            fetchSystemState(!userTouchedDept)
        })
    }

    if (idInput) {
        idInput.addEventListener('input', () => {
            clearPlanAlert()
            const cleaned = normalizePlanId(idInput.value)
            if (planSelect) {
                let matched = ''
                for (let i = 0; i < planSelect.options.length; i++) {
                    if (planSelect.options[i].value === cleaned) {
                        matched = cleaned
                        break
                    }
                }
                planSelect.value = matched
            }
            fetchSystemState(!userTouchedDept)
        })
    }

    if (deptSelect) {
        deptSelect.addEventListener('change', () => {
            userTouchedDept = true
            syncDeptTiles()
            fetchSystemState(false)
        })
    }

    tiles.forEach((tile) => {
        tile.addEventListener('click', () => {
            userTouchedDept = true
            if (deptSelect) {
                deptSelect.value = tile.getAttribute('data-dept')
            }
            syncDeptTiles()
            fetchSystemState(false)
        })
    })

    // Recommended ROLE chips: touch/click immediately adds or toggles the role inside #id_role
    const roleChips = document.querySelectorAll('.cbe-role-chip')
    function syncRoleChips () {
        const current = roleInput ? (roleInput.value || '').toLowerCase() : ''
        roleChips.forEach((chip) => {
            const roleVal = (chip.getAttribute('data-role') || '').toLowerCase()
            chip.classList.toggle('is-active', Boolean(roleVal && current.indexOf(roleVal) !== -1))
        })
    }

    roleChips.forEach((chip) => {
        chip.addEventListener('click', (e) => {
            e.preventDefault()
            if (!roleInput) return
            const picked = chip.getAttribute('data-role')
            const existing = (roleInput.value || '').trim()
            if (!existing) {
                roleInput.value = picked
            } else if (existing.toLowerCase().indexOf(picked.toLowerCase()) === -1) {
                roleInput.value = `${existing} / ${picked}`
            }
            syncRoleChips()
            roleInput.focus()
        })
    })

    if (roleInput) {
        roleInput.addEventListener('input', syncRoleChips)
    }

    // Application Dropdown + Plus (+) Sign Add & Save as Dropdown Option
    function showRegisterStatus (msg, isError) {
        if (!appRegisterStatus) return
        appRegisterStatus.textContent = msg
        appRegisterStatus.style.display = 'block'
        appRegisterStatus.className = isError ? 'cbe-app-register-status is-error' : 'cbe-app-register-status is-success'
    }

    function setCreatorOpen (open) {
        if (!newAppCreator) return
        newAppCreator.style.display = open ? 'table' : 'none'
        if (open && newAppInput) {
            newAppInput.focus()
        }
    }

    function upsertDropdownOption (name) {
        if (!appSelect || !name) return
        const lower = name.trim().toLowerCase()
        let existingOpt = null
        let addNewOpt = null
        for (let i = 0; i < appSelect.options.length; i++) {
            const opt = appSelect.options[i]
            if (opt.value === '__add_new__') {
                addNewOpt = opt
            } else if (opt.value.trim().toLowerCase() === lower) {
                existingOpt = opt
            }
        }
        if (!existingOpt) {
            existingOpt = document.createElement('option')
            existingOpt.value = name
            existingOpt.textContent = name
            if (addNewOpt) {
                appSelect.insertBefore(existingOpt, addNewOpt)
            } else {
                appSelect.appendChild(existingOpt)
            }
        }
        appSelect.value = existingOpt.value
        lastValidApp = existingOpt.value
    }

    function saveNewApplication () {
        if (!newAppInput) return
        const typedName = (newAppInput.value || '').trim()
        if (!typedName) {
            showRegisterStatus('Enter an Application name first.', true)
            newAppInput.focus()
            return
        }
        const csrfInput = formEl.querySelector('input[name="csrfmiddlewaretoken"]')
        const csrfToken = csrfInput ? csrfInput.value : ''

        fetch(registerAppUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ name: typedName })
        })
            .then((r) => r.json())
            .then((data) => {
                if (!data || !data.ok) {
                    showRegisterStatus((data && data.error) || 'Could not save Application.', true)
                    return
                }
                upsertDropdownOption(data.name)
                newAppInput.value = ''
                setCreatorOpen(false)
                showRegisterStatus(`Saved "${data.name}" into Application dropdown for all users.`, false)
            })
            .catch(() => {
                showRegisterStatus('Failed to save Application. Please try again.', true)
            })
    }

    if (appSelect) {
        appSelect.addEventListener('change', () => {
            if (appSelect.value === '__add_new__') {
                setCreatorOpen(true)
            } else {
                lastValidApp = appSelect.value || ''
                setCreatorOpen(false)
            }
        })
    }

    if (addAppToggle) {
        addAppToggle.addEventListener('click', (e) => {
            e.preventDefault()
            const isOpen = newAppCreator && newAppCreator.style.display !== 'none'
            setCreatorOpen(!isOpen)
        })
    }

    if (saveAppBtn) {
        saveAppBtn.addEventListener('click', (e) => {
            e.preventDefault()
            saveNewApplication()
        })
    }

    if (newAppInput) {
        newAppInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault()
                saveNewApplication()
            }
        })
    }

    if (cancelAppBtn) {
        cancelAppBtn.addEventListener('click', (e) => {
            e.preventDefault()
            if (newAppInput) newAppInput.value = ''
            if (appSelect && appSelect.value === '__add_new__') {
                appSelect.value = lastValidApp || ''
            }
            setCreatorOpen(false)
        })
    }

    if (sevSelect) {
        sevSelect.addEventListener('change', syncSeverityBadge)
    }

    syncDeptTiles()
    syncSeverityBadge()
    syncRoleChips()
    initCbeTestTypeControls()

    if (window.location.search && window.location.search.indexOf('open_import=1') !== -1) {
        const openImportBtn = document.getElementById('cbe-open-import-btn')
        if (openImportBtn) {
            window.setTimeout(() => { openImportBtn.click() }, 50)
        }
    }
}

function populateProductCategory () {
    const productId = $('#id_product').val()

    if (productId === null) {
        $('#add_id_category').addClass('disabled')
    } else {
        $('#add_id_category').removeClass('disabled')
    }

    const safeProductId = encodeURIComponent(productId === null ? '' : String(productId))
    const href = $('#add_id_category')[0].href
    $('#add_id_category')[0].href = href.slice(0, href.indexOf('&product'))
    $('#add_id_category')[0].href += `&product=${safeProductId}`
    $('#id_category').find('option').remove()
    updateCategorySelectFromProduct()
}
