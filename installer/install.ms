-- Composer a0.011 -- installer
-- 1) Copies composer.py into <userscripts>\python (a directory searched by
--    python.ExecuteFile, per Autodesk docs "Executing Python from MAXScript").
-- 2) Copies the multi-resolution PNG icons into <usericons>\Dark|Light.
-- 3) Defines a macroScript; evaluating the definition (re)writes
--    "AD Tools-Composer.mcr" in the usermacros folder, per Autodesk docs
--    "Defining Macro Scripts".
(
    local srcDir  = getFilenamePath (getThisScriptFilename())
    local srcFile = srcDir + "composer.py"
    -- Run straight from the repository: the script sits in ..\src.
    if not (doesFileExist srcFile) do srcFile = srcDir + "..\\src\\composer.py"

    local pyDir = (getDir #userScripts) + "\\python"
    if not (doesFileExist pyDir) do makeDir pyDir all:true

    local dstFile = pyDir + "\\composer.py"
    -- Only once the source is known to be there: a failed install must not
    -- take the installed copy away.
    if (doesFileExist srcFile) and (doesFileExist dstFile) do deleteFile dstFile

    -- Toolbar icons: 3ds Max finds them by iconName in <usericons>\Dark|Light.
    for theme in #("Dark", "Light") do
    (
        local dstIconDir = (getDir #userIcons) + "\\" + theme
        if not (doesFileExist dstIconDir) do makeDir dstIconDir all:true
        for sz in #(24, 30, 36, 48) do
        (
            local iconFile = "Composer_" + (sz as string) + ".png"
            local srcIcon  = srcDir + "icons\\" + theme + "\\" + iconFile
            local dstIcon  = dstIconDir + "\\" + iconFile
            if doesFileExist srcIcon do
            (
                if doesFileExist dstIcon do deleteFile dstIcon
                copyFile srcIcon dstIcon
            )
        )
    )

    if (doesFileExist srcFile) and (copyFile srcFile dstFile) then
    (
        macroScript Composer
        category:"AD Tools"
        toolTip:"Composer (Python)"
        buttonText:"Composer"
        iconName:"Composer"
        (
            python.ExecuteFile ((getDir #userScripts) + "\\python\\composer.py")
        )

        messageBox ("Composer a0.011 installed.\n\n" +
                    "Script copied to:\n" + dstFile + "\n\n" +
                    "Customize > Customize User Interface > Toolbars,\n" +
                    "Category: \"AD Tools\", drag \"Composer\" onto a toolbar.") \
                   title:"Composer"
    )
    else
        messageBox ("Install FAILED: could not copy\n" + srcFile + "\nto\n" + dstFile) \
                   title:"Composer"
)
