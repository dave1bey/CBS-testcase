import { initializeDateTimePicker } from '../../../../static/js/datetime_picker'
import { dataTableJsonRPC, jsonRPC } from '../../../../static/js/jsonrpc'
import { exportButtons } from '../../../../static/js/datatables_common'
import {
    escapeHTML,
    discoverNestedTestPlans,
    updateComponentSelectFromProduct, updateCategorySelectFromProduct,
    updateParamsToSearchTags, updateTestPlanSelectFromProduct
} from '../../../../static/js/utils'

const DEPARTMENT_LABELS = {
    retail_banking: 'Retail Banking',
    finance_treasury: 'Finance and Treasury',
    credit: 'Credit',
    international_banking: 'International Banking'
}

const SEVERITY_LABELS = {
    critical: 'S1 (Critical)',
    high: 'S2 (High)',
    medium: 'S3 (Medium)',
    low: 'S4 (Low)'
}

const RESULT_LABELS = {
    pass: 'Pass',
    fail: 'Fail',
    deferred: 'Deferred',
    pending: 'Pending'
}

function preProcessData (data, callbackF) {
    const caseIds = []
    data.forEach(function (element) {
        caseIds.push(element.id)
    })

    // get tags for all objects
    const tagsPerCase = {}
    jsonRPC('Tag.filter', { case__in: caseIds }, function (tags) {
        tags.forEach(function (element) {
            if (tagsPerCase[element.case] === undefined) {
                tagsPerCase[element.case] = []
            }

            // push only if unique
            if (tagsPerCase[element.case].indexOf(element.name) === -1) {
                tagsPerCase[element.case].push(element.name)
            }
        })

        // get components for all objects
        const componentsPerCase = {}
        jsonRPC('Component.filter', { cases__in: caseIds }, function (components) {
            components.forEach(function (element) {
                if (componentsPerCase[element.cases] === undefined) {
                    componentsPerCase[element.cases] = []
                }

                // push only if unique
                if (componentsPerCase[element.cases].indexOf(element.name) === -1) {
                    componentsPerCase[element.cases].push(element.name)
                }
            })

            // augment data set with additional info
            data.forEach(function (element) {
                if (element.id in tagsPerCase) {
                    element.tag_names = tagsPerCase[element.id]
                } else {
                    element.tag_names = []
                }

                if (element.id in componentsPerCase) {
                    element.component_names = componentsPerCase[element.id]
                } else {
                    element.component_names = []
                }
            })

            callbackF({ data }) // renders everything
        })
    })
}

export function pageTestcasesSearchReadyHandler () {
    initializeDateTimePicker('#id_before')
    initializeDateTimePicker('#id_after')

    const table = $('#resultsTable').DataTable({
        pageLength: $('#navbar').data('defaultpagesize'),
        ajax: function (data, callbackF, settings) {
            const params = {}

            if ($('#id_case_code').val()) {
                params.case_code__icontains = $('#id_case_code').val()
            }

            if ($('#id_summary').val()) {
                params.summary__icontains = $('#id_summary').val()
            }

            if ($('#id_department').val()) {
                params.department = $('#id_department').val()
            }

            const testTypeVal = ($('#id_test_type_filter').val() || '').trim()
            if (testTypeVal) {
                params.test_type__iexact = testTypeVal
            }

            if ($('#id_risk_level').val()) {
                params.risk_level = $('#id_risk_level').val()
            }

            if ($('#id_before').val()) {
                params.create_date__lte = $('#id_before').data('DateTimePicker').date().format('YYYY-MM-DD 23:59:59')
            }

            if ($('#id_after').val()) {
                params.create_date__gte = $('#id_after').data('DateTimePicker').date().format('YYYY-MM-DD 00:00:00')
            }

            if ($('#id_product').val() && $('#include_product').is(':checked')) {
                params.category__product = $('#id_product').val()
            };

            if ($('#id_category').val()) {
                params.category = $('#id_category').val()
            };

            if ($('#id_component').val()) {
                params.component = $('#id_component').val()
            };

            if ($('#id_priority').val().length > 0) {
                params.priority__in = $('#id_priority').val()
            };

            if ($('#id_status').val().length > 0) {
                params.case_status__in = $('#id_status').val()
            };

            const authorQuery = ($('#id_author').val() || '').trim()
            if (authorQuery) {
                params.author__username__icontains = authorQuery
            };

            if ($('#id_default_tester').val()) {
                params.default_tester__username__startswith = $('#id_default_tester').val()
            };

            if ($('#id_run').val()) {
                params.executions__run__in = [$('#id_run').val()]
            };

            const testPlanIds = selectedPlanIds()
            if (testPlanIds.length) {
                params.plan__in = testPlanIds
            }

            if ($('input[name=is_automated]:checked').val() === 'true') {
                params.is_automated = true
            };

            if ($('input[name=is_automated]:checked').val() === 'false') {
                params.is_automated = false
            };

            const text = $('#id_text').val()
            if (text) {
                params.text__icontains = text
            };

            const remarkQuery = ($('#id_remark').val() || '').trim()
            if (remarkQuery) {
                params.notes__icontains = remarkQuery
            };

            updateParamsToSearchTags('#id_tag', params)

            dataTableJsonRPC('TestCase.filter', params, callbackF, preProcessData)
        },
        select: {
            className: 'success',
            style: 'multi',
            selector: 'td > input'
        },
        columns: [
            {
                data: null,
                sortable: false,
                orderable: false,
                target: 1,
                className: 'js-select-checkbox noVis',
                render: function (data, type, full, meta) {
                    return `<input type="checkbox" value="${data.id}" name="row-check">`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const code = data.case_code ? data.case_code : `TC-${data.id}`
                    return '<a href="/case/' + data.id + '/" target="_parent"><span class="cts-code-chip">' + escapeHTML(code) + '</span></a>'
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const base = '<a href="/case/' + data.id + '/" target="_parent" class="cts-row-link">' + escapeHTML(data.summary) + '</a>'
                    if (data.notes) {
                        return base + '<div style="margin-top:4px;"><span class="cts-pill" style="background:#f3e8fa; color:#531459; border:1px solid #d8b4fe;"><span class="fa fa-tag"></span> ' + escapeHTML(data.notes) + '</span></div>'
                    }
                    return base
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const prio = data.priority__value || '-'
                    const sevKey = data.risk_level || 'medium'
                    const sevLabel = SEVERITY_LABELS[sevKey] || sevKey
                    return `${escapeHTML(prio)} &bull; <span class="cts-pill cts-risk-${escapeHTML(sevKey)}">${escapeHTML(sevLabel)}</span>`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const deptKey = data.department || 'retail_banking'
                    return '<span class="cts-pill cts-pill-soft">' + escapeHTML(DEPARTMENT_LABELS[deptKey] || deptKey) + '</span>'
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const raw = (data.test_type || 'functional').trim()
                    const lower = raw.toLowerCase()
                    const label = lower === 'technical' ? 'Technical' : (lower === 'functional' ? 'Functional' : raw)
                    return '<span class="cts-pill cts-pill-soft">' + escapeHTML(label) + '</span>'
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    return escapeHTML(data.category__product__name || '-')
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    return escapeHTML(data.role || '-')
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const resKey = data.test_result || 'pending'
                    const resLabel = RESULT_LABELS[resKey] || resKey
                    return `<span class="cts-pill cts-result-${escapeHTML(resKey)}">${escapeHTML(resLabel)}</span>`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const authorName = data.author__username || '-'
                    let html = `<span class="cts-pill cts-pill-soft"><span class="fa fa-user"></span> ${escapeHTML(authorName)}</span>`
                    if (data.default_tester__username) {
                        html += `<div style="margin-top:3px;"><span class="cts-pill cts-pill-soft"><span class="fa fa-user-plus"></span> Tester: ${escapeHTML(data.default_tester__username)}</span></div>`
                    }
                    return html
                }
            },
            { data: 'case_status__name' },
            { data: 'create_date' }
        ],
        dom: 'Biptip',
        buttons: exportButtons,
        language: {
            info: $('#main-element').data('trans-x-records-found'),
            infoEmpty: $('#main-element').data('trans-no-records-found'),
            loadingRecords: '<div class="spinner spinner-lg"></div>',
            processing: '<div class="spinner spinner-lg"></div>',
            thousands: '',
            zeroRecords: $('#main-element').data('trans-no-records-found')
        },
        order: [[1, 'asc']]
    })

    const canDelete = $('#main-element').data('can-delete') === 1 || $('#main-element').data('can-delete') === '1'
    const canAssignTester = $('#main-element').data('can-assign-tester') === 1 || $('#main-element').data('can-assign-tester') === '1'
    if (window.location.href.indexOf('allow_select') === -1 && !canDelete && !canAssignTester) {
        table.on('draw.dt', function () {
            $('.js-select-checkbox').hide()
        })
    }

    function bindBulkSelectionForm (formEl, emptyMsg, extraValidator) {
        if (!formEl) return
        formEl.addEventListener('submit', function (event) {
            const checkedIds = []
            document.querySelectorAll("input[name='row-check']:checked").forEach((cb) => {
                if (cb.value) checkedIds.push(cb.value)
            })
            if (!checkedIds.length) {
                event.preventDefault()
                window.alert(emptyMsg)
                return
            }
            if (typeof extraValidator === 'function' && !extraValidator()) {
                event.preventDefault()
                return
            }
            formEl.querySelectorAll('input[name="case_ids"]').forEach((el) => el.remove())
            checkedIds.forEach((idVal) => {
                const inp = document.createElement('input')
                inp.type = 'hidden'
                inp.name = 'case_ids'
                inp.value = idVal
                formEl.appendChild(inp)
            })
        })
    }

    bindBulkSelectionForm(
        document.getElementById('cbe-bulk-delete-form'),
        'Select at least one test case checkbox to delete.'
    )
    bindBulkSelectionForm(
        document.getElementById('cbe-bulk-tester-form'),
        'Select at least one test case checkbox to attach a Responsible / Default Tester.',
        () => {
            const sel = document.getElementById('id_bulk_default_tester')
            if (sel && !sel.value) {
                window.alert('Please choose a Responsible / Default Tester from the dropdown first.')
                return false
            }
            return true
        }
    )

    const selectAllButton = $('#check-all')

    selectAllButton.click(function () {
        const rowCheckboxInputButton = $("input:checkbox[name='row-check']")
        const isChecked = selectAllButton.prop('checked')
        rowCheckboxInputButton.prop('checked', isChecked)
        isChecked ? table.rows().select() : table.rows().deselect()
    })

    table.on('select', function (e, dt, type, indexes) {
        if (type === 'row') {
            const totalRows = $("input:checkbox[name='row-check']").length
            const selectedRows = $("input:checkbox[name='row-check']:checked").length
            selectAllButton.prop('checked', totalRows === selectedRows)
        }
    })

    table.on('deselect', function (e, dt, type, indexes) {
        if (type === 'row') {
            selectAllButton.prop('checked', false)
        }
    })

    $('#select-btn').click(function (event) {
        event.preventDefault()
        const testCaseIDs = []

        table.rows({ selected: true }).data().each(function (selected) {
            testCaseIDs.push(selected.id)
        })

        if (testCaseIDs && window.opener) {
            window.opener.addTestCases(testCaseIDs, window)
        }

        return false
    })

    $('#btn_search').click(function () {
        table.ajax.reload()
        return false // so we don't actually send the form
    })

    $('#id_product').change(function () {
        updateComponentSelectFromProduct()
        updateCategorySelectFromProduct()
        updateTestPlanSelectFromProduct({ parent: null }, discoverNestedTestPlans)
    })

    if (window.location.href.indexOf('product') > -1) {
        $('#id_product').change()
    }
}

function selectedPlanIds () {
    const selectedIds = $('#id_test_plan').val()
    const childIds = []

    // search for children of each selected TP
    if ($('#id_include_child_tps').is(':checked')) {
        for (const id of selectedIds) {
            const option = $(`#id_test_plan option[value="${id}"]`)[0]

            // scan all DOM elements after the selected one for child test plans
            // b/c they are rendered as subsequent <options> with different
            // leading space indentation
            let sibling = option.nextElementSibling
            const indentation = option.text.search(/\S|$/)

            while (sibling !== null && sibling.text.search(/\S|$/) > indentation) {
                // everything that starts with a space is considered a child TP
                childIds.push(sibling.value)
                sibling = sibling.nextElementSibling
            }
        }
    }

    return selectedIds.concat(childIds)
}
