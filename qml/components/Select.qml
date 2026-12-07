import QtQuick
import QtQuick.Controls
import QtQuick.Window

/*
 * Dropdown built from a Popup + ListView rather than the platform ComboBox so
 * the popup keeps the dark reference styling on every OS. Options are
 * [{ value, label }]; the control emits `selected` and never overwrites the
 * bound `value`.
 */
Item {
    id: root

    property var options: []
    property var value
    property string placeholder: "Select"
    property int fieldHeight: Math.round(44 * Design.uiScale)
    // Compact headers show the stable abbreviation and keep the full licensed
    // edition name available on hover. Toolbar option lists can use the same
    // abbreviation without truncating every row.
    property bool abbreviateValue: false
    property bool abbreviateOptions: false

    signal selected(var value)

    implicitHeight: fieldHeight
    implicitWidth: Math.round(180 * Design.uiScale)

    readonly property int rowHeight: Math.round(36 * Design.uiScale)
    readonly property int preferredHeight: Math.min(340, options.length * rowHeight + 12)
    // The list may be shorter than its content when the window is too small for
    // the preferred height.  The ListView keeps its own wheel/scrollbar scroll
    // in that case, and the placement below never runs off-screen.
    property int availableHeight: 340

    function attachToWindow() {
        var target = Window.contentItem
        if (!target)
            return
        if (popup.parent !== target)
            popup.parent = target
    }

    function moveCurrent(delta) {
        if (options.length === 0)
            return
        var next = Math.max(0, Math.min(options.length - 1,
                                       list.currentIndex + delta))
        list.currentIndex = next
        list.positionViewAtIndex(next, ListView.Contain)
    }

    function selectCurrent() {
        if (list.currentIndex < 0 || list.currentIndex >= options.length)
            return
        root.selected(options[list.currentIndex].value)
        popup.close()
    }

    Component.onCompleted: attachToWindow()

    // `window` is null while the SettingsOverlay is being built.  The old
    // conditional `parent:` binding was evaluated once at that point and never
    // re-evaluated, so the popup stayed parented to this Select and was
    // clipped by the settings ScrollView.  Reparent when the item enters the
    // window instead, before the popup is opened.
    onWindowChanged: {
        attachToWindow()
        if (popup.visible)
            popup.updatePosition()
    }

    function labelFor(candidate) {
        for (var i = 0; i < options.length; i++) {
            if (options[i].value === candidate)
                return options[i].label
        }
        return placeholder
    }

    function indexFor(candidate) {
        for (var i = 0; i < options.length; i++) {
            if (options[i].value === candidate)
                return i
        }
        return -1
    }

    function shortLabelFor(candidate) {
        var label = labelFor(candidate)
        var split = label.indexOf(" · ")
        return split > 0 ? label.slice(0, split) : label
    }

    readonly property bool hovered: area.containsMouse
    activeFocusOnTab: true

    function togglePopup() {
        popup.visible ? popup.close() : popup.open()
    }

    Rectangle {
        anchors.fill: parent
        radius: 10
        border.width: 1
        border.color: root.activeFocus ? Design.focusRing
                      : (root.hovered || popup.visible ? Design.buttonBorder : Design.inputBorder)
        color: Design.inputBg
    }

    Text {
        anchors.left: parent.left
        anchors.leftMargin: 14
        anchors.right: chevron.left
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        text: root.abbreviateValue ? root.shortLabelFor(root.value) : root.labelFor(root.value)
        color: Design.textPrimary
        elide: Text.ElideRight
        font.family: Design.uiFamily
        font.pixelSize: Design.fontLabel
        font.weight: Font.Medium
        font.letterSpacing: -0.36 * Design.trackingScale
    }

    Icon {
        id: chevron
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        name: "chevron-down"
        size: 14
        color: Design.textSecondary
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            root.forceActiveFocus()
            root.togglePopup()
        }
    }

    ToolTip.visible: area.containsMouse && root.abbreviateValue && !popup.visible
    ToolTip.text: root.labelFor(root.value)
    ToolTip.delay: 450

    Popup {
        id: popup

        // Draw in the window content item, not inside the control's clipped
        // panel. A Popup declared inside a PanelFrame could not rise above the
        // sibling panels: its lower rows were hidden behind the workspace.
        // Content-item parenting makes the list a top-level overlay and lets
        // the placement below use that coordinate space.  The parent is set by
        // attachToWindow() once the Select enters the window; see above.
        objectName: root.objectName !== "" ? root.objectName + "Popup" : "selectPopup"
        z: 100000

        // Open upwards when the row sits too low in the window for the list to
        // fit, then clamp both axes to the window.  The measure is taken every
        // time the popup opens, whenever its height settles and on window
        // resize: the inspector scrolls, so a position captured once when the
        // control was created can be stale.
        property real anchorTop: 0
        property bool openUp: false

        function updatePosition() {
            if (!parent)
                return
            var gap = 6
            var edge = 8
            var origin = root.mapToItem(parent, 0, 0)
            var windowWidth = parent.width
            var windowHeight = parent.height
            if (windowWidth <= 0 || windowHeight <= 0)
                return
            anchorTop = origin.y
            var below = windowHeight - (anchorTop + root.height + gap) - edge
            var above = anchorTop - gap - edge
            // The side with more room owns the list.  availableHeight can be
            // smaller than preferredHeight, in which case the ListView scrolls
            // internally; the popup is still fully inside the window.
            openUp = below < root.preferredHeight && above > below
            root.availableHeight = Math.max(72, openUp ? above : below)
            var actualHeight = Math.min(root.preferredHeight, root.availableHeight)
            x = Math.max(edge, Math.min(origin.x, windowWidth - width - edge))
            y = openUp ? anchorTop - actualHeight - gap
                       : anchorTop + root.height + gap
            y = Math.max(edge, Math.min(y, windowHeight - actualHeight - edge))
        }

        onAboutToShow: {
            root.attachToWindow()
            list.currentIndex = Math.max(0, root.indexFor(root.value))
            updatePosition()
        }
        onOpened: {
            list.forceActiveFocus()
            list.positionViewAtIndex(list.currentIndex, ListView.Contain)
        }
        onHeightChanged: if (visible) updatePosition()

        Connections {
            target: popup.parent
            enabled: popup.visible
            function onWidthChanged() { popup.updatePosition() }
            function onHeightChanged() { popup.updatePosition() }
        }

        x: 0
        y: 0
        width: root.width
        height: Math.min(root.preferredHeight, root.availableHeight)
        padding: 6
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        background: Rectangle {
            // VSL dropdown panel: flat dark-200 fill, 1 px boundary.
            radius: 10
            border.width: 1
            border.color: Design.buttonBorder
            color: Design.surface1
        }

        contentItem: ListView {
            id: list
            objectName: root.objectName !== "" ? root.objectName + "List"
                                                 : "selectList"
            clip: true
            model: root.options
            boundsBehavior: Flickable.StopAtBounds
            focus: true
            activeFocusOnTab: true
            ScrollBar.vertical: VslScrollBar { }

            // Handle both mouse-wheel and touchpad pixel deltas explicitly.
            // The native ListView wheel path is reliable for a mouse, but an
            // offscreen/synthetic touchpad event can arrive without a usable
            // angle delta; this keeps the popup's scroll range authoritative.
            WheelHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                acceptedModifiers: Qt.NoModifier
                onWheel: function (wheel) {
                    var dy = wheel.pixelDelta.y !== 0
                             ? wheel.pixelDelta.y
                             : (wheel.angleDelta.y / 120) * 60
                    if (dy === 0)
                        return
                    var maximum = Math.max(0, list.contentHeight - list.height)
                    list.contentY = Math.max(0, Math.min(maximum,
                                                         list.contentY - dy))
                    wheel.accepted = true
                }
            }

            // Popup focus is on this ListView, so it owns the keyboard
            // contract: arrows, page keys, Home/End and Enter.  Setting the
            // current row explicitly also makes the current row visible.
            Keys.onPressed: function (event) {
                if (event.key === Qt.Key_Up) {
                    root.moveCurrent(-1)
                    event.accepted = true
                } else if (event.key === Qt.Key_Down) {
                    root.moveCurrent(1)
                    event.accepted = true
                } else if (event.key === Qt.Key_PageUp) {
                    root.moveCurrent(-Math.max(1, Math.floor(height / root.rowHeight) - 1))
                    event.accepted = true
                } else if (event.key === Qt.Key_PageDown) {
                    root.moveCurrent(Math.max(1, Math.floor(height / root.rowHeight) - 1))
                    event.accepted = true
                } else if (event.key === Qt.Key_Home) {
                    root.moveCurrent(-root.options.length)
                    event.accepted = true
                } else if (event.key === Qt.Key_End) {
                    root.moveCurrent(root.options.length)
                    event.accepted = true
                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                    root.selectCurrent()
                    event.accepted = true
                }
            }

            delegate: Item {
                id: rowItem
                required property var modelData
                required property int index

                // Stable handle for the interaction audits: option labels are not
                // unique ("Disabled" also appears as a status word).
                objectName: "selectOption:" + modelData.value
                width: list.width
                height: Math.round(36 * Design.uiScale)

                Rectangle {
                    anchors.fill: parent
                    radius: 6
                    color: rowMouse.containsMouse ? Design.surface2
                         : (root.value === modelData.value ? Design.surface3 : "transparent")
                }

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 10
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.abbreviateOptions
                          ? modelData.label.split(" · ")[0]
                          : modelData.label
                    color: root.value === modelData.value ? Design.textPrimary : Design.textSecondary
                    elide: Text.ElideRight
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        root.selected(rowItem.modelData.value)
                        popup.close()
                    }
                }
            }
        }
    }
}
