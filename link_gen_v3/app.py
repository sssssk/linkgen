"""
链接生成系统V3 - 增强版
支持密码池、一次性密码保护
"""

from flask import Flask, request, jsonify, send_file, render_template, session, redirect, url_for
from flask_cors import CORS
import os
import hashlib
import uuid
from datetime import datetime, timedelta
import time
from link_gen_v3_mysql_database import LinkDatabaseV3
from password_pool import PasswordPool

app = Flask(__name__)
app.secret_key = 'link_gen_v3_secret_key_2026'
CORS(app)

# 初始化数据库
db = LinkDatabaseV3()
password_pool = PasswordPool()

# 配置上传目录
UPLOAD_FOLDER = '/var/www/link_gen_v3/uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024  # 32MB限制

# 确保上传目录存在
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

@app.route('/')
def index():
    """首页 - 游客下载页面"""
    return render_template('index.html')

@app.route('/admin')
def admin_login():
    """管理员登录页面"""
    if 'admin_logged_in' in session:
        return redirect('/link-gen-v3/admin/dashboard')
    return render_template('login.html')

@app.route('/admin/login', methods=['POST'])
def admin_login_post():
    """管理员登录处理（表单提交）"""
    username = request.form.get('username', '')
    password = request.form.get('password', '')
    
    if db.verify_admin(username, password):
        session['admin_logged_in'] = True
        session['admin_username'] = username
        return redirect('/link-gen-v3/admin/dashboard')
    else:
        return render_template('login.html', error='用户名或密码错误')

@app.route('/api/admin/login', methods=['POST'])
def admin_login_api():
    """管理员登录API"""
    try:
        data = request.get_json()
        username = data.get('username', '')
        password = data.get('password', '')
        
        if db.verify_admin(username, password):
            session['admin_logged_in'] = True
            session['admin_username'] = username
            return jsonify({
                'success': True,
                'message': '登录成功'
            })
        else:
            return jsonify({
                'success': False,
                'message': '用户名或密码错误'
            })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'登录失败: {str(e)}'
        })

@app.route('/admin/dashboard')
def admin_dashboard():
    """管理员仪表板"""
    if 'admin_logged_in' not in session:
        return redirect('/link-gen-v3/admin')
    return render_template('admin.html')

@app.route('/api/admin/logout')
def admin_logout():
    """管理员退出登录"""
    session.pop('admin_logged_in', None)
    session.pop('admin_username', None)
    return redirect('/link-gen-v3/admin')

@app.route('/admin/logout')
def admin_logout_redirect():
    """管理员退出登录（直接访问）"""
    session.pop('admin_logged_in', None)
    session.pop('admin_username', None)
    return redirect('/link-gen-v3/admin')

@app.route('/api/files/upload', methods=['POST'])
def upload_file():
    """上传文件API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': '没有选择文件'})
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'message': '没有选择文件'})
        
        # 生成唯一文件名
        original_name = file.filename
        file_ext = os.path.splitext(original_name)[1]
        filename = f"{uuid.uuid4().hex}{file_ext}"
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        
        # 保存文件
        file.save(file_path)
        file_size = os.path.getsize(file_path)
        
        # 添加到数据库
        file_id = db.add_file(filename, original_name, file_path, file_size, session.get('admin_username', 'admin'))
        
        if file_id:
            return jsonify({
                'success': True,
                'message': '文件上传成功',
                'file_id': file_id,
                'filename': original_name
            })
        else:
            # 删除上传的文件
            if os.path.exists(file_path):
                os.remove(file_path)
            return jsonify({'success': False, 'message': '数据库保存失败'})
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'上传失败: {str(e)}'})

@app.route('/api/links/create', methods=['POST'])
def create_link():
    """创建下载链接API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        data = request.get_json()
        file_id = data.get('file_id')
        max_downloads = data.get('max_downloads', 1)
        valid_minutes = data.get('valid_minutes', 60)
        ip_download_limit = data.get('ip_download_limit', 1)
        ip_time_window_minutes = data.get('ip_time_window_minutes', 60)
        
        link_code = db.create_link(file_id, max_downloads, valid_minutes, ip_download_limit, ip_time_window_minutes)
        
        if link_code:
            return jsonify({
                'success': True,
                'message': '链接创建成功',
                'link_code': link_code
            })
        else:
            return jsonify({'success': False, 'message': '链接创建失败'})
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'创建链接失败: {str(e)}'})

@app.route('/api/links/verify', methods=['POST'])
def verify_link():
    """验证链接API"""
    try:
        data = request.get_json()
        link_code = data.get('link_code', '').strip()
        password = data.get('password', '').strip()  # 获取密码
        
        if len(link_code) != 12:
            return jsonify({'success': False, 'message': '链接代码格式错误'})
        
        # 获取链接信息，检查是否需要密码
        link_info = db.get_link_info(link_code)
        if not link_info:
            return jsonify({'success': False, 'message': '链接不存在'})
        
        # 检查链接是否需要密码保护
        require_password = data.get('require_password', False)
        
        # 如果需要密码，先验证密码
        if require_password and password:
            valid, msg = password_pool.verify_and_consume(password, link_code)
            if not valid:
                return jsonify({'success': False, 'message': msg})
        
        # 检查下载权限
        ip_address = request.remote_addr
        can_download, message = db.can_download(link_code, ip_address)
        
        if can_download:
            link_info = db.get_link_info(link_code)
            return jsonify({
                'success': True,
                'message': message,
                'file_info': {
                    'original_name': link_info['original_name'],
                    'file_size': link_info['file_size'],
                    'expires_at': link_info['expires_at'].isoformat()
                }
            })
        else:
            return jsonify({'success': False, 'message': message})
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'验证失败: {str(e)}'})

@app.route('/api/files/download')
def download_file():
    """下载文件API"""
    try:
        link_code = request.args.get('link_code', request.args.get('code', '')).strip()
        password = request.args.get('password', '').strip()  # 获取密码
        
        if len(link_code) != 12:
            return jsonify({'success': False, 'message': '链接代码格式错误'})
        
        # 获取链接信息
        link_info = db.get_link_info(link_code)
        if not link_info:
            return jsonify({'success': False, 'message': '文件不存在'})
        
        # 验证密码（如果提供了密码）
        if password:
            valid, msg = password_pool.verify_and_consume(password, link_code)
            if not valid:
                return jsonify({'success': False, 'message': msg})
        
        # 检查下载权限
        ip_address = request.remote_addr
        can_download, message = db.can_download(link_code, ip_address)
        
        if not can_download:
            return jsonify({'success': False, 'message': message})
        
        # 记录下载
        user_agent = request.headers.get('User-Agent', '')
        db.record_download(link_code, ip_address, user_agent)
        
        # 返回文件
        file_path = link_info['file_path']
        if os.path.exists(file_path):
            return send_file(file_path, as_attachment=True, download_name=link_info['original_name'])
        else:
            return jsonify({'success': False, 'message': '文件不存在'})
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'下载失败: {str(e)}'})

@app.route('/api/admin/files')
def get_files_list():
    """获取文件列表API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        files = db.get_all_files()
        # 为每个文件添加下载链接
        base_url = request.host_url.rstrip('/') if request.host_url else ''
        for f in files:
            if f.get('link_code'):
                f['download_url'] = f"{base_url}/link-gen-v3/api/files/download?code={f['link_code']}"
            else:
                f['download_url'] = None
        return jsonify({
            'success': True,
            'files': files
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'获取文件列表失败: {str(e)}'})

@app.route('/api/admin/files/<int:file_id>/links')
def get_file_links(file_id):
    """获取文件的所有链接（取件码）API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        links = db.get_file_links(file_id)
        return jsonify({
            'success': True,
            'file_id': file_id,
            'links_count': len(links),
            'links': links
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'获取链接列表失败: {str(e)}'})

@app.route('/api/admin/files/<int:file_id>/toggle', methods=['POST'])
def toggle_file_status(file_id):
    """切换文件状态（上线/下线）API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        success, message = db.toggle_file_status(file_id)
        return jsonify({'success': success, 'message': message})
    except Exception as e:
        return jsonify({'success': False, 'message': f'操作失败: {str(e)}'})

@app.route('/api/admin/files/<int:file_id>', methods=['DELETE'])
def delete_file(file_id):
    """删除文件API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        success, message = db.delete_file(file_id)
        return jsonify({'success': success, 'message': message})
    except Exception as e:
        return jsonify({'success': False, 'message': f'删除失败: {str(e)}'})

# ============ 密码池管理API ============

@app.route('/api/password/pool/generate', methods=['POST'])
def generate_password_pool():
    """生成密码池API"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        data = request.get_json() or {}
        count = data.get('count', 100)
        
        if count < 10 or count > 1000:
            return jsonify({'success': False, 'message': '密码数量需在10-1000之间'})
        
        success, msg = password_pool.generate_pool(count)
        
        if success:
            status = password_pool.get_pool_status()
            return jsonify({
                'success': True,
                'message': msg,
                'status': status
            })
        else:
            return jsonify({'success': False, 'message': msg})
    
    except Exception as e:
        return jsonify({'success': False, 'message': f'生成失败: {str(e)}'})

@app.route('/api/password/pool/status')
def get_password_pool_status():
    """获取密码池状态"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        status = password_pool.get_pool_status()
        return jsonify({
            'success': True,
            'status': status
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/password/pool/clear', methods=['POST'])
def clear_used_passwords():
    """清除已使用的密码"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        success, msg = password_pool.clear_used()
        if success:
            status = password_pool.get_pool_status()
            return jsonify({
                'success': True,
                'message': msg,
                'status': status
            })
        else:
            return jsonify({'success': False, 'message': msg})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/password/pool/list')
def list_password_pool():
    """获取密码池列表"""
    if 'admin_logged_in' not in session:
        return jsonify({'success': False, 'message': '请先登录'})
    
    try:
        passwords = password_pool.get_password_list(limit=50)
        return jsonify({
            'success': True,
            'passwords': passwords
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/password/verify', methods=['POST'])
def verify_password():
    """验证密码（不消费）"""
    try:
        data = request.get_json()
        password = data.get('password', '').strip().upper()
        link_code = data.get('link_code', '').strip()
        
        if not password:
            return jsonify({'success': False, 'message': '请输入密码'})
        
        try:
            conn = password_pool.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, link_code, used FROM password_pool WHERE password = %s",
                (password,)
            )
            result = cursor.fetchone()
            cursor.close()
            
            if not result:
                return jsonify({'success': False, 'message': '密码错误'})
            
            pwd_id, stored_link_code, used = result
            
            if used:
                return jsonify({'success': False, 'message': '密码已被使用'})
            
            if link_code and stored_link_code and stored_link_code != link_code:
                return jsonify({'success': False, 'message': '密码不匹配此链接'})
            
            return jsonify({'success': True, 'message': '密码正确'})
            
        except Exception as e:
            return jsonify({'success': False, 'message': f'验证失败: {str(e)}'})
    
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@app.route('/api/health')
def health_check():
    """健康检查API"""
    return jsonify({
        'status': 'ok',
        'timestamp': datetime.now().isoformat(),
        'version': 'v3.1',
        'password_pool': password_pool.get_pool_status()
    })

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=5012, help='服务端口')
    parser.add_argument('--host', type=str, default='0.0.0.0', help='服务地址')
    args = parser.parse_args()
    
    print(f"🚀 链接生成系统V3启动中...")
    print(f"📊 数据库: MySQL")
    print(f"🔐 密码池: 已启用")
    print(f"🌐 服务地址: http://{args.host}:{args.port}")
    print(f"📁 上传目录: {UPLOAD_FOLDER}")
    
    app.run(host=args.host, port=args.port, debug=False)
