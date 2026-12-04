import QtQuick
import "../components"

/*
 * Scriptures workspace, VSL from VSL's nested ResizableGroup tree
 * (App.tsx / ResizableGroup.tsx):
 *
 *   outer:        left workspace | right column
 *   left rows:    transcript/detections/live | browser/preview
 *   left top:     transcript | detections | live display
 *   left bottom:  browser | preview
 *   right rows:   main output | queue
 *
 * Every boundary is draggable. A drag moves only its two immediate neighbours,
 * exactly like the VSL primitive; the other panels keep their size.
 * Proportions live in App.layout and survive a restart; the VSL pixel
 * minimums are enforced here, where the current window size is known. When the
 * window is narrower than the sum of the VSL minimums, the minimums are
 * scaled down proportionally rather than letting panels overlap or vanish.
 */
Item {
    id: root

    objectName: "scripturesWorkspace"
    // Enter is the "send to live" shortcut. It is handled here, not as a
    // window-wide Shortcut, so focused text fields, buttons and dialogs keep
    // their own Enter behaviour (key events bubble and are accepted below us).
    focus: true

    // Below desktop widths the VSL minimums already make every panel
    // tight; keep Focus from compressing secondary panels further there.
    readonly property bool focusMode: App.appearance.workspaceMode === "focus" && width >= 1180
    readonly property bool compactMode: App.appearance.workspaceMode === "compact"
    readonly property int gutter: Design.workspaceGutter
    readonly property int outerMargin: Design.workspaceMargin
    readonly property var outerMins: [600, 320]
    readonly property var leftRowMins: [220, 180]
    readonly property var topMins: [200, 220, 260]
    readonly property var bottomMins: [340, 280]
    readonly property var rightMins: [200, 220]

    // Focus mode gives the transcript and presentation more room without
    // touching the persisted proportions. Standard and Compact use the
    // operator's own saved splits unchanged.
    function weightedShares(shares, weights) {
        let total = 0
        let out = []
        for (let i = 0; i < shares.length; ++i) {
            const value = Math.max(0.0001, Number(shares[i]) * weights[i])
            out.push(value)
            total += value
        }
        for (let i = 0; i < out.length; ++i)
            out[i] /= total
        return out
    }

    function weightedPairShare(base, firstWeight, secondWeight) {
        const first = Math.max(0.0001, Number(base) * firstWeight)
        const second = Math.max(0.0001, (1 - Number(base)) * secondWeight)
        return first / (first + second)
    }

    readonly property var topShares: focusMode
        ? weightedShares(App.layout.topColumns, [1.4, 0.85, 0.78])
        : App.layout.topColumns
    readonly property real outerShare: focusMode
        ? weightedPairShare(App.layout.outer, 1.08, 0.92)
        : App.layout.outer
    // The queue's split is the same value as the left rows split: Reference A
    // aligns the top of the queue with the top of the Bible browser, so the
    // row boundary is one line across the whole workspace, not two.
    readonly property real leftRowsShare: focusMode
        ? weightedPairShare(App.layout.leftRows, 1.15, 0.92)
        : App.layout.leftRows
    // The browser spans the transcript and detections columns, so its share of
    // the left area is those two columns together. Standard mode follows the
    // operator's saved bottom split; Focus mode re-derives it from the weighted
    // columns so the browser edge still lands on the live column's edge.
    readonly property real bottomShare: focusMode
        ? topShares[0] + topShares[1]
        : App.layout.bottom

    function sendFromKeyboard(event) {
        if (App.ui.feature !== "scriptures" || App.ui.overlay !== ""
                || !App.workspace.hasSelection) {
            event.accepted = false
            return
        }
        event.accepted = App.sendSelected()
    }

    Keys.onReturnPressed: root.sendFromKeyboard(event)
    Keys.onEnterPressed: root.sendFromKeyboard(event)

    onVisibleChanged: if (visible) root.forceActiveFocus()

    /* VSL absolute minimums, reduced only when they cannot fit. */
    function scaledMins(available, mins) {
        let total = 0
        for (let i = 0; i < mins.length; ++i)
            total += Math.max(1, mins[i])
        const fit = Math.min(1, Math.max(0, available) / Math.max(1, total))
        // Below the VSL pixel minimums, scale them rather than overflow,
        // and leave a little slack so every divider still has somewhere to go.
        const scale = fit < 1 ? fit * 0.72 : 1
        let out = []
        for (let i = 0; i < mins.length; ++i)
            out.push(Math.max(48, mins[i] * scale))
        let floors = 0
        for (let i = 0; i < out.length; ++i)
            floors += out[i]
        if (floors > available && available > 0) {
            const factor = available / floors
            for (let i = 0; i < out.length; ++i)
                out[i] *= factor
        }
        return out
    }

    function pairSizes(total, share, mins) {
        const available = Math.max(0, total - root.gutter)
        if (available <= 0)
            return [0, 0]
        const minimums = root.scaledMins(available, mins)
        let first = share * available
        first = Math.max(minimums[0], Math.min(available - minimums[1], first))
        first = Math.max(0, Math.min(available, first))
        return [first, available - first]
    }

    function threeSizes(total, shares, mins) {
        const available = Math.max(0, total - root.gutter * 2)
        if (available <= 0)
            return [0, 0, 0]
        const minimums = root.scaledMins(available, mins)
        let sizes = []
        for (let i = 0; i < 3; ++i)
            sizes.push(Math.max(0, shares[i]) * available)

        // Pull panels that fall below their minimum back up, taking the
        // difference from whichever neighbours still have slack.
        for (let pass = 0; pass < 4; ++pass) {
            let deficit = 0
            for (let i = 0; i < 3; ++i) {
                if (sizes[i] < minimums[i]) {
                    deficit += minimums[i] - sizes[i]
                    sizes[i] = minimums[i]
                }
            }
            if (deficit <= 0.01)
                break
            let slack = 0
            for (let i = 0; i < 3; ++i)
                slack += Math.max(0, sizes[i] - minimums[i])
            if (slack <= 0.01)
                break
            for (let i = 0; i < 3; ++i) {
                const room = Math.max(0, sizes[i] - minimums[i])
                if (room > 0)
                    sizes[i] -= deficit * room / slack
            }
        }

        let sum = sizes[0] + sizes[1] + sizes[2]
        if (sum > 0 && Math.abs(sum - available) > 0.5) {
            const factor = available / sum
            for (let i = 0; i < 3; ++i)
                sizes[i] *= factor
        }
        return sizes
    }

    function draggedShare(delta, total, share, mins) {
        const available = Math.max(0, total - root.gutter)
        if (available <= 0)
            return share
        const minimums = root.scaledMins(available, mins)
        let first = share * available + delta
        first = Math.max(minimums[0], Math.min(available - minimums[1], first))
        return first / available
    }

    function resizeOuter(delta) {
        App.layout.setOuter(root.draggedShare(delta, outerSplit.width,
                                              App.layout.outer, root.outerMins))
    }

    function resizeLeftRows(delta) {
        App.layout.setLeftRows(root.draggedShare(delta, leftSplit.height,
                                                 App.layout.leftRows, root.leftRowMins))
    }

    function resizeBottom(delta) {
        App.layout.setBottom(root.draggedShare(delta, bottomSplit.width,
                                               App.layout.bottom, root.bottomMins))
    }

    function resizeRight(delta) {
        App.layout.setRightRows(root.draggedShare(delta, rightSplit.height,
                                                  App.layout.rightRows, root.rightMins))
    }

    function resizeTop(index, delta) {
        const available = Math.max(0, topSplit.width - root.gutter * 2)
        if (available <= 0)
            return
        const minimums = root.scaledMins(available, root.topMins)
        let sizes = root.threeSizes(topSplit.width, root.topShares, root.topMins)
        let first = sizes[index]
        const previous = first
        const second = sizes[index + 1]
        const pair = first + second
        first = Math.max(minimums[index],
                         Math.min(pair - minimums[index + 1], first + delta))
        if (Math.abs(first - previous) < 0.5)
            return
        sizes[index] = first
        sizes[index + 1] = pair - first
        App.layout.setTopColumns(sizes[0] / available,
                                 sizes[1] / available,
                                 sizes[2] / available)
        // The lower browser edge is re-synced when the drag settles, not on
        // every step: writing the bottom split mid-drag would re-run the whole
        // column layout while the pointer is still moving.
    }

    function syncBottomToColumns() {
        if (focusMode)
            return
        const available = Math.max(0, topSplit.width - root.gutter * 2)
        if (available <= 0)
            return
        const sizes = root.threeSizes(topSplit.width, root.topShares, root.topMins)
        App.layout.setBottom((sizes[0] + sizes[1]) / available)
    }

    Row {
        id: outerSplit

        anchors.fill: parent
        anchors.margins: root.outerMargin
        spacing: 0
        readonly property var sizes: root.pairSizes(width, root.outerShare, root.outerMins)

        Item {
            id: leftArea
            width: outerSplit.sizes[0]
            height: outerSplit.height

            Column {
                id: leftSplit

                width: parent.width
                height: parent.height
                spacing: 0
                readonly property var sizes: root.pairSizes(height, root.leftRowsShare,
                                                            root.leftRowMins)

                Item {
                    id: topRow
                    width: parent.width
                    height: leftSplit.sizes[0]

                    Row {
                        id: topSplit

                        anchors.fill: parent
                        spacing: 0
                        readonly property var sizes: root.threeSizes(width,
                                                                     root.topShares,
                                                                     root.topMins)

                        TranscriptPanel {
                            objectName: "panel:transcript"
                            width: topSplit.sizes[0]
                            height: topSplit.height
                        }

                        ResizeHandle {
                            objectName: "split:top-transcript"
                            vertical: true
                            onMoved: (delta) => root.resizeTop(0, delta)
                            onStepped: (delta) => { root.resizeTop(0, delta); root.syncBottomToColumns(); App.layout.commit() }
                            onFinished: { root.syncBottomToColumns(); App.layout.commit() }
                        }

                        DetectionsPanel {
                            objectName: "panel:detections"
                            width: topSplit.sizes[1]
                            height: topSplit.height
                        }

                        ResizeHandle {
                            objectName: "split:top-detections"
                            vertical: true
                            onMoved: (delta) => root.resizeTop(1, delta)
                            onStepped: (delta) => { root.resizeTop(1, delta); root.syncBottomToColumns(); App.layout.commit() }
                            onFinished: { root.syncBottomToColumns(); App.layout.commit() }
                        }

                        LiveDisplayPanel {
                            objectName: "panel:live"
                            width: topSplit.sizes[2]
                            height: topSplit.height
                        }
                    }
                }

                ResizeHandle {
                    objectName: "split:left-rows"
                    vertical: false
                    onMoved: (delta) => root.resizeLeftRows(delta)
                    onStepped: (delta) => { root.resizeLeftRows(delta); App.layout.commit() }
                    onFinished: App.layout.commit()
                }

                Item {
                    id: bottomRow
                    width: parent.width
                    height: leftSplit.sizes[1]

                    Row {
                        id: bottomSplit

                        anchors.fill: parent
                        spacing: 0
                        readonly property var sizes: root.pairSizes(width, root.bottomShare,
                                                                    root.bottomMins)

                        BookSearchPanel {
                            objectName: "panel:browser"
                            width: bottomSplit.sizes[0]
                            height: bottomSplit.height
                        }

                        ResizeHandle {
                            objectName: "split:bottom"
                            vertical: true
                            onMoved: (delta) => root.resizeBottom(delta)
                            onStepped: (delta) => { root.resizeBottom(delta); App.layout.commit() }
                            onFinished: App.layout.commit()
                        }

                        PreviewPanel {
                            objectName: "panel:preview"
                            width: bottomSplit.sizes[1]
                            height: bottomSplit.height
                        }
                    }
                }
            }
        }

        ResizeHandle {
            objectName: "split:outer"
            vertical: true
            onMoved: (delta) => root.resizeOuter(delta)
            onStepped: (delta) => { root.resizeOuter(delta); App.layout.commit() }
            onFinished: App.layout.commit()
        }

        Item {
            id: rightArea
            width: outerSplit.sizes[1]
            height: outerSplit.height

            Column {
                id: rightSplit

                width: parent.width
                height: parent.height
                spacing: 0
                readonly property var sizes: root.pairSizes(height, root.leftRowsShare,
                                                            root.rightMins)

                MainOutputPanel {
                    objectName: "panel:main"
                    width: parent.width
                    height: rightSplit.sizes[0]
                }

                ResizeHandle {
                    objectName: "split:right-rows"
                    vertical: false
                    onMoved: (delta) => root.resizeRight(delta)
                    onStepped: (delta) => { root.resizeRight(delta); App.layout.commit() }
                    onFinished: App.layout.commit()
                }

                QueuePanel {
                    objectName: "panel:queue"
                    width: parent.width
                    height: rightSplit.sizes[1]
                }
            }
        }
    }
}
