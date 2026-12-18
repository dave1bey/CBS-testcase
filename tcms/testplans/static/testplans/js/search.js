import { dataTableJsonRPC, jsonRPC } from '../../../../static/js/jsonrpc'
import { exportButtons } from '../../../../static/js/datatables_common'
import { escapeHTML, selectedVisibleCheckboxes } from '../../../../static/js/utils'

let testPlanIdsFromBackend = []
let hiddenChildRows = {}

function preProcessData (data, callbackF) {
    testPlanIdsFromBackend = []
    hiddenChildRows = {}

    data.forEach(function (element) {
        testPlanIdsFromBackend.push(element.id)
    })

    // get tags for all objects (preserved for export/child helpers)
    const tagsPerPlan = {}
    if (!testPlanIdsFromBackend.length) {
        callbackF({ data })
        return
    }
    jsonRPC('Tag.filter', { plan__in: testPlanIdsFromBackend }, function (tags) {
        tags.forEach(function (element) {
            if (tagsPerPlan[element.plan] === undefined) {
                tagsPerPlan[element.plan] = []
            }
            if (tagsPerPlan[element.plan].indexOf(element.name) === -1) {
                tagsPerPlan[element.plan].push(element.name)
            }
        })

        data.forEach(function (element) {
            element.tag = element.id in tagsPerPlan ? tagsPerPlan[element.id] : []
        })

        callbackF({ data })
    })
}

export function pageTestplansSearchReadyHandler () {
    const multiCloneButton = {
        text: '<i class="fa fa-clone"> </i>',
        titleAttr: 'Clone',
        action: function (e, dt, node, config) {
            const selectedTestPlans = selectedVisibleCheckboxes(
                '#resultsTable tbody input.row-select',
                $('#main-element').data('trans-no-testplans-selected')
            ).toArray().map(checkbox => $(checkbox).data('plan-id'))

            if (selectedTestPlans.length === 0) {
                return false
            }

            const firstPlan = encodeURIComponent(selectedTestPlans.shift())
            const encodedSelectedTestPlans = selectedTestPlans.map((planId) => encodeURIComponent(planId))
            window.location.assign(`/plan/${firstPlan}/clone/?p=${encodedSelectedTestPlans.join('&p=')}`)
        }
    }

    const rowsNotShownMessage = $('#main-element').data('trans-some-rows-not-shown')
    const table = $('#resultsTable').DataTable({
        pageLength: $('#navbar').data('defaultpagesize'),
        ajax: function (data, callbackF, settings) {
            const params = {}

            const planIdVal = ($('#id_plan_code').val() || '').trim()
            if (planIdVal) {
                params.plan_id_search = planIdVal
            }

            const nameVal = ($('#id_name').val() || '').trim()
            if (nameVal) {
                params.name__icontains = nameVal
            }

            const authorVal = ($('#id_author').val() || '').trim()
            if (authorVal) {
                params.author__username__icontains = authorVal
            }

            const minCasesVal = ($('#id_min_cases').val() || '').trim()
            if (minCasesVal !== '' && !Number.isNaN(Number(minCasesVal))) {
                params.case_count__gte = parseInt(minCasesVal, 10)
            }

            const maxCasesVal = ($('#id_max_cases').val() || '').trim()
            if (maxCasesVal !== '' && !Number.isNaN(Number(maxCasesVal))) {
                params.case_count__lte = parseInt(maxCasesVal, 10)
            }

            const finishAfterVal = ($('#id_finish_after').val() || '').trim()
            if (finishAfterVal) {
                params.target_finish_date__gte = finishAfterVal
            }

            const finishBeforeVal = ($('#id_finish_before').val() || '').trim()
            if (finishBeforeVal) {
                params.target_finish_date__lte = finishBeforeVal
            }

            const attachedVal = ($('#id_has_attachments').val() || '').trim()
            if (attachedVal) {
                params.has_attachments = attachedVal
            }

            dataTableJsonRPC('TestPlan.filter', params, callbackF, preProcessData)
        },
        columns: [
            {
                data: null,
                orderable: false,
                className: 'noVis',
                render: function (data, type, full, meta) {
                    return `<input type="checkbox" class="row-select" data-plan-id="${data.id}">`
                }
            },
            {
                data: null,
                defaultContent: '',
                orderable: false,
                className: 'noVis',
                createdCell: function (td, cellData, rowData, rowIndex, colIndex) {
                    if (rowData.children__count > 0) {
                        $(td).addClass('dt-control')
                    }
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const code = data.plan_code ? data.plan_code : `TP-${data.id}`
                    return `<a href="/plan/${data.id}/" target="_parent"><span class="cts-code-chip">${escapeHTML(code)}</span></a>`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    let result = '<a href="/plan/' + data.id + '/" target="_parent" class="cts-row-link">' + escapeHTML(data.name) + '</a>'
                    result = result + ` <span class="pficon pficon-rebalance children-not-shown-message" title="${rowsNotShownMessage}"></span>`
                    if (!data.is_active) {
                        result = '<strike>' + result + '</strike>'
                    }
                    return result
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const raw = (data.test_type || 'functional').trim()
                    const lower = raw.toLowerCase()
                    const label = lower === 'technical' ? 'Technical' : (lower === 'functional' ? 'Functional' : raw)
                    return `<span class="cts-pill cts-pill-soft">${escapeHTML(label)}</span>`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const cnt = Number(data.case_count || 0)
                    return `<span class="cts-badge-pill">${cnt} case(s)</span>`
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    return data.target_finish_date
                        ? `<span class="cts-pill cts-pill-soft"><span class="fa fa-calendar"></span> ${escapeHTML(data.target_finish_date)}</span>`
                        : '<span class="text-muted">-</span>'
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    const acnt = Number(data.attachment_count || 0)
                    if (acnt > 0) {
                        return `<span class="label label-success"><span class="fa fa-paperclip"></span> ${acnt} file(s)</span>`
                    }
                    return '<span class="label label-default">0</span>'
                }
            },
            {
                data: null,
                render: function (data, type, full, meta) {
                    return `<span class="cts-pill cts-pill-soft"><span class="fa fa-user"></span> ${escapeHTML(data.author__username || '-')}</span>`
                }
            },
            { data: 'create_date' }
        ],
        rowCallback: function (row, data, index) {
            $(row).addClass(`test-plan-row-${data.id}`)

            if (testPlanIdsFromBackend.indexOf(data.parent) > -1) {
                if (!hiddenChildRows[data.parent]) {
                    hiddenChildRows[data.parent] = []
                }
                hiddenChildRows[data.parent].push(row)
                $(row).hide()
            }
        },
        drawCallback: function (settings) {
            const data = this.api().data()
            $('.children-not-shown-message').hide()

            data.each(function (row) {
                if (row.children__count) {
                    const selectedChildren = hiddenChildRows[row.id] ? hiddenChildRows[row.id] : []

                    if (row.children__count > selectedChildren.length) {
                        $(`.test-plan-row-${row.id} .children-not-shown-message`).show()
                    }

                    if (selectedChildren.length === 0) {
                        $(`.test-plan-row-${row.id} .dt-control`).toggleClass('dt-control')
                    }
                }
            })
        },
        dom: 'Biptip',
        buttons: [
            multiCloneButton,
            ...exportButtons
        ],
        language: {
            info: $('#main-element').data('trans-x-records-found'),
            infoEmpty: $('#main-element').data('trans-no-records-found'),
            loadingRecords: '<div class="spinner spinner-lg"></div>',
            processing: '<div class="spinner spinner-lg"></div>',
            thousands: '',
            zeroRecords: $('#main-element').data('trans-no-records-found')
        },
        order: [[2, 'asc']],
        initComplete: function () {
            $('.js-toolbar-select-all').on('change', function () {
                $('#resultsTable tbody input.row-select:visible').prop('checked', this.checked)
            })
        }
    })

    // Add event listener for opening and closing nested test plans
    $('#resultsTable').on('click', 'td.dt-control', function () {
        const bracket = $(this).find('span')
        const tr = $(this).closest('tr')
        const row = table.row(tr)

        if (row.child.isShown()) {
            hideExpandedChildren(table, row)
            row.child.hide()
            bracket.removeClass('fa-angle-down')
        } else {
            row.child(renderChildrenOf(tr, row.data())).show()
            bracket.addClass('fa-angle-down')
        }
    })

    $('#btn_search').click(function () {
        table.ajax.reload()
        return false
    })

    $('#btn_reset_plan_search').click(function () {
        $('#id_plan_code, #id_name, #id_author, #id_min_cases, #id_max_cases, #id_finish_after, #id_finish_before').val('')
        $('#id_has_attachments').val('')
        table.ajax.reload()
    })
}

function hideExpandedChildren (table, parentRow) {
    const children = hiddenChildRows[parentRow.data().id]
    children.forEach(
        function (element) {
            const row = table.row($(element))
            if (row.child.isShown()) {
                row.child.hide()
            }
            if (hiddenChildRows[row.data().id]) {
                hideExpandedChildren(table, row)
            }
        }
    )
}

function renderChildrenOf (parentRow, data) {
    const parentPadding = $(parentRow).find('td').css('padding-left').replace('px', '')
    const childPadding = parseInt(parentPadding) + 5

    const children = hiddenChildRows[data.id]
    $(children).find('td').css('border', '0').css('padding-left', `${childPadding}px`)
    return $(children).show()
}
