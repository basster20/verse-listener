import QtQuick

/* The theme designer canvas dot grid, painted once per resize. */
Canvas {
    id: root

    property color dotColor: "#262423"
    property real spacing: 26
    property real radius: 1.0

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        ctx.fillStyle = root.dotColor
        for (var y = root.spacing / 2; y < height; y += root.spacing) {
            for (var x = root.spacing / 2; x < width; x += root.spacing) {
                ctx.beginPath()
                ctx.arc(x, y, root.radius, 0, Math.PI * 2)
                ctx.fill()
            }
        }
    }

    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onVisibleChanged: if (visible) requestPaint()
}
