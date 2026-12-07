import QtQuick
import QtQuick.Controls

/* Text input matching the VSL field (`hk`): rounded-[10px], flat dark-200
 * fill, 1 px dark-250 boundary, 12 px medium text at -0.36 tracking. The
 * previous recessed gradient was invented depth; the VSL field is flat. */
TextField {
    id: root

    // A field that submits on Enter announces it here; the default keeps the
    // original behaviour (finish editing, keep the key inside the field).
    signal submitted(string text)
    property bool submitOnEnter: false

    implicitHeight: Math.round(44 * Design.uiScale)
    leftPadding: 14
    rightPadding: 14
    topPadding: 0
    bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter

    color: Design.textPrimary
    placeholderTextColor: Design.textTertiary
    selectionColor: Design.accent
    selectedTextColor: "#ffffff"
    font.family: Design.uiFamily
    font.pixelSize: Design.fontLabel
    font.weight: Font.Medium
    font.letterSpacing: -0.36 * Design.trackingScale
    selectByMouse: true

    // A text field owns Enter: it finishes editing and never lets the key
    // bubble up to the Scriptures "send to live" handler.
    Keys.onReturnPressed: function(event) {
        root.editingFinished()
        if (root.submitOnEnter)
            root.submitted(root.text)
        event.accepted = true
    }
    Keys.onEnterPressed: function(event) {
        root.editingFinished()
        if (root.submitOnEnter)
            root.submitted(root.text)
        event.accepted = true
    }

    background: Rectangle {
        radius: 10
        border.width: 1
        border.color: root.activeFocus ? Design.focusRing : Design.inputBorder
        color: Design.inputBg

        Behavior on border.color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
    }
}
