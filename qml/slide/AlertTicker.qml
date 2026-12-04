import QtQuick

/*
 * VSL scrolling alert: one message with the VSL default 40 px
 * type, red band and configurable speed. It is an overlay on the same broadcast
 * canvas as Scripture, not a second presentation renderer or output state.
 *
 * The marquee advances from the elapsed wall time of each tick, so its rate is
 * px/s regardless of frame rate, and a speed change takes effect on the next
 * tick without restarting the message or moving it back to the right edge.
 */
Item {
    id: root

    property string text: ""
    // Composer-only empty state. The broadcast canvas never sets this, so an
    // alert with no message still draws nothing on air.
    property string placeholder: ""
    property color background: "#E11D2F"
    property color textColor: "#FFFFFF"
    property int fontSize: 40
    property real speed: 80
    property bool paused: false
    property bool scroll: true
    // VSL "Scroll count": full passes before the alert stops. A static
    // alert has no passes and stays up until Stop or Clear.
    property int repeatCount: 2
    property int completedPasses: 0
    property string family: Design.uiFamily

    signal passCompleted()

    clip: true
    implicitHeight: Math.max(52, Math.round(fontSize * 1.6))

    Rectangle {
        anchors.fill: parent
        color: root.background
    }

    Text {
        id: label
        y: (root.height - height) / 2
        text: root.placeholder !== "" ? (root.text !== "" ? root.text : root.placeholder)
                                             : root.text
        color: root.textColor
        opacity: root.text !== "" ? 1 : 0.74
        font.family: root.family
        font.pixelSize: root.fontSize
        font.weight: Font.Medium
        wrapMode: Text.NoWrap
        visible: !measure.visible
    }

    Text {
        id: measure
        visible: false
        text: root.placeholder !== "" ? (root.text !== "" ? root.text : root.placeholder)
                                             : root.text
        font.family: root.family
        font.pixelSize: root.fontSize
        font.weight: Font.Medium
    }

    readonly property real travel: root.width + label.implicitWidth
    //: Diagnostic: one full pass at the current speed, in milliseconds.
    readonly property real duration: Math.max(300, root.travel / Math.max(10, root.speed) * 1000)
    property bool running: root.text !== "" && !root.paused && root.scroll
                           && (root.repeatCount <= 0
                               || root.completedPasses < root.repeatCount)

    // Measured by the settings audit: the marquee's own position and the
    // painted label box, so speed and type size are proven from the rendered
    // composition rather than from the control that set them.
    readonly property real offset: label.x
    readonly property real labelWidth: label.implicitWidth
    readonly property real labelHeight: label.height

    function restart() {
        root.completedPasses = 0
        if (!root.scroll || root.text === "") {
            label.x = (root.width - label.implicitWidth) / 2
            return
        }
        label.x = root.width
    }

    function advance(seconds) {
        if (root.travel <= 0)
            return
        label.x -= root.speed * Math.max(0, Math.min(0.25, seconds))
        if (label.x <= -label.implicitWidth) {
            root.completedPasses += 1
            root.passCompleted()
            if (root.repeatCount <= 0 || root.completedPasses < root.repeatCount)
                label.x = root.width
        }
    }

    onTextChanged: restart()
    onPlaceholderChanged: restart()
    onWidthChanged: restart()
    onScrollChanged: restart()
    onRepeatCountChanged: restart()
    Component.onCompleted: restart()

    Timer {
        id: tick
        interval: 16
        repeat: true
        running: root.running
        property double last: 0
        onRunningChanged: last = 0
        onTriggered: {
            if (!root.running) {
                last = 0
                return
            }
            var now = Date.now()
            if (last > 0)
                root.advance((now - last) / 1000)
            last = now
        }
    }
}
