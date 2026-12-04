import QtQuick

/*
 * Wrapped text that shrinks to fit a height budget.
 *
 * Qt Quick lays the text out for real (shaping, wrapping, line height), then
 * this item compares the laid-out height with the budget and reduces the pixel
 * size by the measured ratio. Because a smaller size usually needs fewer lines,
 * the ratio overshoots slightly downward, so the result always fits and never
 * oscillates. The size resets whenever the content, width or budget changes.
 *
 * The shadow is a second, offset text rather than a bitmap, so it scales with
 * the typography. It is a hard shadow: no blur is claimed or implemented.
 */
Item {
    id: root

    property string text: ""
    property string family: "Sans Serif"
    property real baseSize: 40
    property int weight: Font.Normal
    property color color: "#ffffff"
    property int alignment: Text.AlignHCenter
    property real lineHeight: 1.2
    property real letterSpacing: 0
    property int capitalization: Text.MixedCase
    property real maxHeight: 10000
    property real minSize: 6

    property bool shadowEnabled: false
    property color shadowColor: "#000000"
    property real shadowOpacity: 0.5
    property real shadowOffsetX: 0
    property real shadowOffsetY: 3

    property real effectiveSize: Math.max(minSize, baseSize)
    property bool fitting: false

    width: parent ? parent.width : 0
    height: mainText.height
    implicitHeight: mainText.height

    function refit() {
        if (root.fitting || !mainText || mainText.width <= 0)
            return
        root.fitting = true
        // The previous verse's layout is still the last one Qt measured when a
        // text or width change arrives. Force the current text through layout
        // before reading contentHeight, otherwise a long passage is painted at
        // the full theme size until the next event-loop refit shrinks it, and a
        // short passage can inherit the previous passage's shrunken size.
        mainText.forceLayout()
        var changed = false
        if (mainText.contentHeight > root.maxHeight + 0.5 && root.effectiveSize > root.minSize + 0.2) {
            var target = Math.max(root.minSize,
                                  root.effectiveSize * (root.maxHeight / mainText.contentHeight) * 0.985)
            if (target < root.effectiveSize - 0.25) {
                root.effectiveSize = target
                mainText.forceLayout()
                changed = true
            }
        }
        root.fitting = false
        if (changed)
            Qt.callLater(root.refit)
    }

    function resetFit() {
        if (root.fitting) {
            Qt.callLater(root.resetFit)
            return
        }
        root.effectiveSize = Math.max(root.minSize, root.baseSize)
        refit()
        // Font shaping can still correct itself one frame later on some
        // platforms; the deferred pass is a convergence check, not the fit.
        Qt.callLater(root.refit)
    }

    onBaseSizeChanged: resetFit()
    onMinSizeChanged: resetFit()
    onMaxHeightChanged: resetFit()
    onLineHeightChanged: resetFit()
    onLetterSpacingChanged: resetFit()

    Text {
        id: shadowText
        visible: root.shadowEnabled
        x: root.shadowOffsetX
        y: root.shadowOffsetY
        width: root.width
        text: root.text
        color: root.shadowColor
        opacity: root.shadowOpacity
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        horizontalAlignment: root.alignment
        font.family: root.family
        font.pixelSize: root.effectiveSize
        font.weight: root.weight
        font.letterSpacing: root.letterSpacing
        font.capitalization: root.capitalization
        lineHeight: root.lineHeight
        lineHeightMode: Text.ProportionalHeight
    }

    Text {
        id: mainText
        width: root.width
        text: root.text
        color: root.color
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        horizontalAlignment: root.alignment
        font.family: root.family
        font.pixelSize: root.effectiveSize
        font.weight: root.weight
        font.letterSpacing: root.letterSpacing
        font.capitalization: root.capitalization
        lineHeight: root.lineHeight
        lineHeightMode: Text.ProportionalHeight
    }

    Connections {
        target: mainText
        // These fire only after the child Text has the new string/width, so the
        // forced measurement cannot use the previous verse's layout.
        function onTextChanged() { Qt.callLater(root.resetFit) }
        function onWidthChanged() { Qt.callLater(root.resetFit) }
        function onContentHeightChanged() {
            if (!root.fitting)
                Qt.callLater(root.refit)
        }
    }
}
