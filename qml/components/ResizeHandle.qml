import QtQuick

/*
 * Splitter between two workspace panels.
 *
 * The 6 px track is exactly the existing gutter, so the handle does not cover
 * panel content and cannot steal clicks from a panel edge. A short, quiet grip
 * makes it discoverable; hover brightens it, dragging shows the accent, and
 * keyboard focus (Tab) supports the same 16 px steps with the arrow keys.
 *
 * `moved` carries an incremental delta in scene pixels. The page decides how
 * to apply it to its ratios and which neighbours are affected.
 */
Item {
    id: root

    // A vertical divider sits between side-by-side panels and resizes width.
    property bool vertical: true
    property real thickness: 6
    property bool dragging: false
    property real lastScene: 0

    signal moved(real delta)
    signal finished()
    signal stepped(real delta)

    width: vertical ? thickness : (parent ? parent.width : thickness)
    height: vertical ? (parent ? parent.height : thickness) : thickness
    activeFocusOnTab: true
    z: 2

    Accessible.role: Accessible.Separator
    Accessible.name: vertical ? "Resize workspace columns" : "Resize workspace rows"
    Accessible.description: "Drag, or use the arrow keys, to resize the adjacent panels."
    Accessible.focusable: true

    function finishDrag() {
        if (!dragging)
            return
        dragging = false
        finished()
    }

    function finishKeyboard(delta) {
        if (delta !== 0)
            stepped(delta)
    }

    Rectangle {
        anchors.centerIn: parent
        width: root.vertical ? 1 : 18
        height: root.vertical ? 18 : 1
        radius: 0.5
        color: root.dragging || root.activeFocus ? Design.accent
             : area.containsMouse ? Design.borderSubtle
             : Design.surface3
        opacity: root.dragging || area.containsMouse || root.activeFocus ? 1 : 0.9

        Behavior on color { ColorAnimation { duration: 90 } }
    }

    MouseArea {
        id: area

        anchors.fill: parent
        hoverEnabled: true
        preventStealing: true
        cursorShape: root.vertical ? Qt.SizeHorCursor : Qt.SizeVerCursor

        onPressed: (mouse) => {
            const point = root.mapToItem(null, mouse.x, mouse.y)
            root.lastScene = root.vertical ? point.x : point.y
            root.dragging = true
        }

        onPositionChanged: (mouse) => {
            if (!root.dragging)
                return
            const point = root.mapToItem(null, mouse.x, mouse.y)
            const scene = root.vertical ? point.x : point.y
            const delta = scene - root.lastScene
            root.lastScene = scene
            if (Math.abs(delta) >= 0.5)
                root.moved(delta)
        }

        onReleased: root.finishDrag()
        onCanceled: root.finishDrag()
    }

    Keys.onLeftPressed: if (root.vertical) root.finishKeyboard(-16)
    Keys.onRightPressed: if (root.vertical) root.finishKeyboard(16)
    Keys.onUpPressed: if (!root.vertical) root.finishKeyboard(-16)
    Keys.onDownPressed: if (!root.vertical) root.finishKeyboard(16)
}
