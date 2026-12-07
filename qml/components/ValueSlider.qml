import QtQuick
import QtQuick.Controls

/* Label + value readout + slider, matching the reference inspector rows. */
Column {
    id: root

    property string label: ""
    property real value: 0
    property real from: 0
    property real to: 100
    property real stepSize: 1
    property int decimals: 0
    property string suffix: ""
    property string displayText: ""
    // Alerts uses the VSL 14 px label; the inspector keeps its compact
    // 12 px row so this shared control does not reflow unrelated panels.
    property int labelSize: Design.fontLabel

    signal moved(real value)

    width: parent ? parent.width : 0
    spacing: 8
    opacity: enabled ? 1 : 0.45

    Item {
        width: parent.width
        height: root.label !== "" ? 18 : 0
        visible: root.label !== ""

        Text {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: root.label
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: root.labelSize
            font.weight: Font.Medium
            font.letterSpacing: -0.42 * Design.trackingScale
        }

        Text {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: root.displayText !== ""
                  ? root.displayText
                  : root.value.toFixed(root.decimals) + root.suffix
            color: Design.textSecondary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
            font.letterSpacing: -0.36 * Design.trackingScale
        }
    }

    Slider {
        id: slider
        width: parent.width
        height: Math.round(22 * Design.uiScale)
        from: root.from
        to: root.to
        stepSize: root.stepSize
        snapMode: Slider.SnapAlways
        leftPadding: 0
        rightPadding: 0
        topPadding: 0
        bottomPadding: 0

        Component.onCompleted: value = root.value
        onMoved: root.moved(value)

        Binding {
            target: slider
            property: "value"
            value: root.value
            when: !slider.pressed
            restoreMode: Binding.RestoreNone
        }

        background: Rectangle {
            x: 0
            y: (slider.height - 4) / 2
            width: slider.availableWidth
            height: 4
            radius: 2
            color: Design.surface3

            Rectangle {
                width: slider.visualPosition * parent.width
                height: 4
                radius: 2
                color: Design.accent
            }
        }

        handle: Rectangle {
            x: slider.visualPosition * (slider.availableWidth - width)
            y: (slider.height - height) / 2
            width: 14
            height: 14
            radius: 7
            color: "#ffffff"
            border.width: slider.pressed ? 3 : 0
            border.color: Design.accentSoft
        }
    }
}
