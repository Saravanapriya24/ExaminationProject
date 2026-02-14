# PowerShell script to convert Jinja2 templates to EJS

$templatesDir = "c:\Users\HP\Pictures\system\templates"
$viewsDir = "c:\Users\HP\Pictures\system\views"

# Get all .html files
$files = Get-ChildItem -Path $templatesDir -Filter "*.html"

foreach ($file in $files) {
    $content = Get-Content $file.FullName -Raw
    
    # Skip if already processed
    if ($file.Name -in @('index.html', 'login.html', 'register.html', 'base.html')) {
        continue
    }
    
    # Convert Jinja2 syntax to EJS
    $content = $content -replace '\{% extends [^\%]+%\}', ''
    $content = $content -replace '\{% block title %\}([^\{]+)\{% endblock %\}', ''
    $content = $content -replace '\{% block content %\}', ''
    $content = $content -replace '\{% endblock %\}', ''
    $content = $content -replace '\{% block scripts %\}', ''
    $content = $content -replace '\{\{ url_for\(''([^'']+)'', ([^\)]+)\) \}\}', '/$1?$2'
    $content = $content -replace '\{\{ url_for\(''([^'']+)''\) \}\}', '/$1'
    $content = $content -replace '\{\{', '<%='
    $content = $content -replace '\}\}', '%>'
    $content = $content -replace '\{%', '<%'
    $content = $content -replace '%\}', '%>'
    
    # Add header, flash, and footer includes
    $htmlTemplate = @"
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>$($file.BaseName.Replace('_', ' ')) - Online Exam</title>
  <link rel="stylesheet" href="/css/styles.css" />
</head>
<body>
  <%- include('partials/header') %>
  
  <main class="page-content">
    <%- include('partials/flash') %>
    
$content
  </main>

  <%- include('partials/footer') %>
</body>
</html>
"@
    
    # Save as .ejs
    $ejsFile = Join-Path $viewsDir ($file.BaseName + ".ejs")
    $htmlTemplate | Out-File -FilePath $ejsFile -Encoding UTF8
    
    Write-Host "Converted: $($file.Name) -> $($file.BaseName).ejs"
}

Write-Host "`nConversion complete!"
