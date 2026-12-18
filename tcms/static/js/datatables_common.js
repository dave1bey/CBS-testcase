// Copyright (c) 2023-2026 Alexander Todorov <atodorov@otb.bg>
// Customized for Commercial Bank of Ethiopia (CBE) — CBS Modernization Test Case

// Licensed under the GPL 2.0 or later: https://www.gnu.org/licenses/old-licenses/gpl-2.0.html

import { CBE_LOGO_DATA_URI } from './cbe_export_brand'

function fitTableToPage (doc) {
    let tableNode = null
    for (let idx = doc.content.length - 1; idx >= 0; idx--) {
        if (doc.content[idx] && doc.content[idx].table) {
            tableNode = doc.content[idx]
            break
        }
    }
    if (!tableNode) return

    const table = tableNode.table
    const columnCount = table.body[0].length
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')
    const widths = []
    const headerFontSize = (doc.styles && doc.styles.tableHeader && doc.styles.tableHeader.fontSize) || 10.5
    const bodyFontSize = (doc.defaultStyle && doc.defaultStyle.fontSize) || 9.5

    for (let column = 0; column < columnCount; column++) {
        const header = table.body[0][column]
        const headerText = header && typeof header === 'object' ? header.text : header
        let longest = ''

        for (let row = 1; row < table.body.length; row++) {
            const cell = table.body[row][column]
            const text = cell && typeof cell === 'object' ? cell.text : cell
            const value = String(text ?? '')

            if (value.length > longest.length) {
                longest = value
            }
        }

        context.font = `bold ${headerFontSize}pt sans-serif`
        const headerWidth = context.measureText(String(headerText ?? '')).width

        context.font = `${bodyFontSize}pt sans-serif`
        const bodyWidth = context.measureText(longest).width

        widths.push(Math.max(headerWidth, bodyWidth, 36))
    }

    const horizontalPadding = 12 * columnCount
    const availableWidth = 1190.55 - doc.pageMargins[0] - doc.pageMargins[2] - horizontalPadding
    const totalWidth = widths.reduce((sum, width) => sum + width, 0)

    if (totalWidth > 0 && availableWidth > 0) {
        table.widths = widths.map(width => width * availableWidth / totalWidth)
    }

    tableNode.layout = {
        fillColor: function (rowIndex) {
            if (rowIndex === 0) return '#531459'
            return rowIndex % 2 === 0 ? '#FAF6FD' : '#FFFFFF'
        },
        hLineColor: function (i) {
            if (i === 0) return '#531459'
            if (i === 1) return '#C59B27'
            return '#E6D8ED'
        },
        vLineColor: function () {
            return '#EFE6F5'
        },
        hLineWidth: function (i) {
            return i === 1 ? 2 : 0.6
        },
        vLineWidth: function () {
            return 0.5
        },
        paddingLeft: function () { return 6 },
        paddingRight: function () { return 6 },
        paddingTop: function () { return 5 },
        paddingBottom: function () { return 5 }
    }

    if (table.body[0]) {
        table.body[0].forEach(cell => {
            if (cell && typeof cell === 'object') {
                cell.color = '#FFFFFF'
                cell.fillColor = '#531459'
                cell.bold = true
            }
        })
    }
}

function cbeTimestamp () {
    const now = new Date()
    return now.toISOString().slice(0, 16).replace('T', ' ')
}

function buildCbeExportFilename () {
    const slug = (document.title || 'Report')
        .replace(/[^a-z0-9]+/gi, '_')
        .replace(/^_+|_+$/g, '')
        .slice(0, 48) || 'Report'
    return `CBE_CBS_${slug}_${new Date().toISOString().slice(0, 10)}`
}

export const exportButtons = [
    {
        extend: 'csv',
        filename: buildCbeExportFilename,
        charset: 'utf-8',
        bom: true,
        exportOptions: {
            columns: ':visible:not(.noVis)'
        },
        text: '<i class="fa fa-th-list" aria-hidden="true"></i> CSV',
        titleAttr: 'Export CBE CSV'
    },
    {
        extend: 'excel',
        filename: buildCbeExportFilename,
        title: 'የኢትዮጵያ ንግድ ባንክ | Commercial Bank of Ethiopia - CBS Modernization Test Case',
        messageTop: 'Commercial Bank of Ethiopia (CBE) — Official CBS Modernization QA Export',
        sheetName: 'CBE Test Export',
        customize: function (xlsx) {
            const styles = xlsx.xl['styles.xml']
            const fills = $('fills', styles)
            const fonts = $('fonts', styles)
            const borders = $('borders', styles)
            const cellXfs = $('cellXfs', styles)

            const purpleFillIdx = fills.children().length
            fills.append('<fill><patternFill patternType="solid"><fgColor rgb="FF531459"/><bgColor indexed="64"/></patternFill></fill>')
            fills.attr('count', purpleFillIdx + 1)

            const softFillIdx = fills.children().length
            fills.append('<fill><patternFill patternType="solid"><fgColor rgb="FFFAF6FD"/><bgColor indexed="64"/></patternFill></fill>')
            fills.attr('count', softFillIdx + 1)

            const whiteFontIdx = fonts.children().length
            fonts.append('<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>')
            fonts.attr('count', whiteFontIdx + 1)

            const goldBorderIdx = borders.children().length
            borders.append('<border><left/><right/><top/><bottom style="medium"><color rgb="FFC59B27"/></bottom><diagonal/></border>')
            borders.attr('count', goldBorderIdx + 1)

            const cbeHeaderStyleIdx = cellXfs.children().length
            cellXfs.append(`<xf numFmtId="0" fontId="${whiteFontIdx}" fillId="${purpleFillIdx}" borderId="${goldBorderIdx}" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>`)
            cellXfs.attr('count', cbeHeaderStyleIdx + 1)

            const sheet = xlsx.xl.worksheets['sheet1.xml']
            $('row[r="1"] c, row[r="2"] c, row[r="3"] c', sheet).attr('s', cbeHeaderStyleIdx)
        },
        exportOptions: {
            columns: ':visible:not(.noVis)'
        },
        text: '<i class="fa fa-file-excel-o" aria-hidden="true"></i> CBE Excel',
        titleAttr: 'Export Custom CBE Excel'
    },
    {
        extend: 'pdf',
        pageSize: 'A3',
        orientation: 'landscape',
        filename: buildCbeExportFilename,
        title: '',
        customize: function (doc) {
            const pageW = 1190.55
            const timestamp = cbeTimestamp()
            const reportTitle = (document.title || 'CBS Modernization Test Case Report')
                .replace(/^CBS Modernization Test Case\s*-\s*/i, '')

            doc.pageMargins = [24, 98, 24, 42]
            doc.defaultStyle = Object.assign({}, doc.defaultStyle, {
                fontSize: 9.5,
                color: '#240528'
            })
            doc.styles = Object.assign({}, doc.styles, {
                tableHeader: {
                    fillColor: '#531459',
                    color: '#FFFFFF',
                    bold: true,
                    fontSize: 10.5,
                    alignment: 'left'
                }
            })

            // Strip generic title block if injected by DataTables
            if (doc.content.length > 0 && doc.content[0].style === 'title') {
                doc.content.shift()
            }

            doc.header = function () {
                return [
                    {
                        canvas: [
                            { type: 'rect', x: 0, y: 0, w: pageW, h: 72, color: '#531459' },
                            { type: 'rect', x: 0, y: 72, w: pageW, h: 4, color: '#C59B27' }
                        ]
                    },
                    {
                        margin: [24, -64, 24, 0],
                        columns: [
                            {
                                width: 52,
                                image: CBE_LOGO_DATA_URI,
                                fit: [48, 48]
                            },
                            {
                                width: '*',
                                margin: [10, 4, 0, 0],
                                stack: [
                                    {
                                        text: 'COMMERCIAL BANK OF ETHIOPIA',
                                        color: '#F3D27A',
                                        bold: true,
                                        fontSize: 10
                                    },
                                    {
                                        text: `CBS Modernization Test Case — ${reportTitle}`,
                                        color: '#FFFFFF',
                                        bold: true,
                                        fontSize: 15,
                                        margin: [0, 2, 0, 0]
                                    }
                                ]
                            },
                            {
                                width: 220,
                                alignment: 'right',
                                margin: [0, 8, 0, 0],
                                stack: [
                                    { text: 'OFFICIAL QA EXPORT', color: '#F3D27A', bold: true, fontSize: 9 },
                                    { text: `Generated: ${timestamp} UTC`, color: '#FFFFFF', fontSize: 9, margin: [0, 3, 0, 0] }
                                ]
                            }
                        ]
                    }
                ]
            }

            doc.footer = function (currentPage, pageCount) {
                return {
                    margin: [24, 8, 24, 0],
                    stack: [
                        {
                            canvas: [
                                { type: 'line', x1: 0, y1: 0, x2: pageW - 48, y2: 0, lineWidth: 1, lineColor: '#C59B27' }
                            ]
                        },
                        {
                            margin: [0, 6, 0, 0],
                            columns: [
                                {
                                    text: 'Commercial Bank of Ethiopia • CBS Modernization Quality Assurance',
                                    color: '#531459',
                                    fontSize: 8.5,
                                    bold: true
                                },
                                {
                                    text: `Page ${currentPage} of ${pageCount}`,
                                    alignment: 'right',
                                    color: '#531459',
                                    fontSize: 8.5,
                                    bold: true
                                }
                            ]
                        }
                    ]
                }
            }

            fitTableToPage(doc)
        },
        exportOptions: {
            columns: ':visible:not(.noVis)'
        },
        text: '<i class="fa fa-file-pdf-o" aria-hidden="true"></i> CBE PDF',
        titleAttr: 'Export Custom CBE PDF'
    },
    {
        extend: 'print',
        title: '',
        customize: function (win) {
            const $body = $(win.document.body)
            const titleText = (document.title || 'CBS Modernization Test Case Report')
            const headerHtml =
                '<div style="background:#531459;color:#ffffff;padding:16px 22px;border-bottom:4px solid #c59b27;border-radius:10px;margin-bottom:18px;display:flex;align-items:center;gap:14px;">' +
                `<img src="${CBE_LOGO_DATA_URI}" style="width:46px;height:46px;border-radius:50%;background:#ffffff;padding:2px;">` +
                '<div>' +
                '<div style="font-size:11px;font-weight:700;color:#f3d27a;letter-spacing:1px;">COMMERCIAL BANK OF ETHIOPIA • የኢትዮጵያ ንግድ ባንክ</div>' +
                `<div style="font-size:18px;font-weight:800;color:#ffffff;">${titleText}</div>` +
                '</div></div>'
            $body.prepend(headerHtml)
            $body.find('table thead th').css({
                background: '#531459',
                color: '#ffffff',
                borderColor: '#c59b27'
            })
        },
        exportOptions: {
            columns: ':visible:not(.noVis)'
        },
        text: '<i class="fa fa-print" aria-hidden="true"></i> Print',
        titleAttr: 'Print CBE Report'
    },
    {
        extend: 'colvis',
        collectionLayout: 'fixed columns',
        columns: ':not(.noVis)',
        text: '<i class="fa fa-eye" aria-hidden="true"></i>',
        titleAttr: 'Column visibility'
    }
]
