from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import json
import os
from datetime import datetime
import secrets
import hashlib

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)

# Add abs filter for Jinja2 templates
@app.template_filter('abs')
def abs_filter(value):
    return abs(value)

# Create data directory if it doesn't exist
DATA_DIR = 'data'
REPORTS_DIR = os.path.join(DATA_DIR, 'reports')
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)

# File paths
USERS_FILE = os.path.join(DATA_DIR, 'users.json')
TRIPS_FILE = os.path.join(DATA_DIR, 'trips.json')
EXPENSES_FILE = os.path.join(DATA_DIR, 'expenses.json')

# Initialize JSON files if they don't exist
def init_files():
    for file_path in [USERS_FILE, TRIPS_FILE, EXPENSES_FILE]:
        if not os.path.exists(file_path):
            with open(file_path, 'w') as f:
                json.dump([], f)

init_files()

# Helper functions for data management
def load_json(file_path):
    try:
        with open(file_path, 'r') as f:
            data = json.load(f)
            # Ensure our storage is list-based; fix if corrupted
            if not isinstance(data, list):
                return []
            return data
    except:
        return []

def save_json(file_path, data):
    with open(file_path, 'w') as f:
        json.dump(data, f, indent=4)

# Simple password hashing
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def check_password(password, hashed):
    return hash_password(password) == hashed

# Routes
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        users = load_json(USERS_FILE)
        user = next((u for u in users if u['username'] == username), None)
        
        if user and check_password(password, user['password']):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['full_name'] = user['full_name']
            
            # Check for pending invite
            if 'pending_invite' in session:
                invite_code = session.pop('pending_invite')
                flash('Login successful!', 'success')
                return redirect(url_for('join_trip', invite_code=invite_code))
            
            flash('Login successful!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password!', 'error')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        full_name = request.form.get('full_name')
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        
        users = load_json(USERS_FILE)
        
        if any(u['username'] == username for u in users):
            flash('Username already exists!', 'error')
            return render_template('register.html')
        
        if any(u['email'] == email for u in users):
            flash('Email already registered!', 'error')
            return render_template('register.html')
        
        new_user = {
            'id': len(users) + 1,
            'full_name': full_name,
            'username': username,
            'email': email,
            'password': hash_password(password),
            'created_at': datetime.now().isoformat()
        }
        
        users.append(new_user)
        save_json(USERS_FILE, users)
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/forgot-password', methods=['POST'])
def forgot_password():
    email = request.form.get('email')
    users = load_json(USERS_FILE)
    
    user = next((u for u in users if u['email'] == email), None)
    
    if user:
        temp_password = f"Temp{user['id']}@2024"
        user['password'] = hash_password(temp_password)
        save_json(USERS_FILE, users)
        flash(f'Password reset successful! Your temporary password is: {temp_password}', 'success')
    else:
        flash('Email not found!', 'error')
    
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    # Show trips the user owns or is a member of
    user_trips = [
        t for t in trips
        if t['user_id'] == session['user_id'] or session.get('username') in t.get('members', [])
    ]
    
    for trip in user_trips:
        trip_expenses = [e for e in expenses if e['trip_id'] == trip['id']]
        total_spent = sum(float(e['amount']) for e in trip_expenses)
        trip['total_spent'] = total_spent
        trip['remaining'] = float(trip['budget']) - total_spent
        trip['percent_used'] = (total_spent / float(trip['budget']) * 100) if float(trip['budget']) > 0 else 0
    
    return render_template('dashboard.html', trips=user_trips, user=session)

@app.route('/create-trip-form')
def create_trip_form():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('create_trip.html', user=session)

@app.route('/create-trip', methods=['POST'])
def create_trip():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    
    members_input = request.form.get('members', '')
    members = [m.strip() for m in members_input.split(',') if m.strip()]
    # Ensure the owner is part of the members list
    owner_username = session.get('username')
    if owner_username and owner_username not in members:
        members.insert(0, owner_username)
    
    # Generate unique invite code
    invite_code = secrets.token_urlsafe(16)
    
    new_trip = {
        'id': len(trips) + 1,
        'user_id': session['user_id'],
        'name': request.form.get('name'),
        'destination': request.form.get('destination'),
        'start_date': request.form.get('start_date'),
        'end_date': request.form.get('end_date'),
        'budget': request.form.get('budget'),
        'members': members,
        'invite_code': invite_code,
        'created_at': datetime.now().isoformat()
    }
    
    trips.append(new_trip)
    save_json(TRIPS_FILE, trips)
    
    # Generate invite link
    invite_link = request.host_url + 'join-trip/' + invite_code
    
    flash('Trip created successfully!', 'success')
    return render_template('trip_created.html', 
                         trip=new_trip, 
                         invite_link=invite_link,
                         user=session)

@app.route('/join-trip/<invite_code>')
def join_trip(invite_code):
    trips = load_json(TRIPS_FILE)
    
    trip = next((t for t in trips if t.get('invite_code') == invite_code), None)
    
    if not trip:
        flash('Invalid invite link!', 'error')
        return redirect(url_for('login'))
    
    # If user is not logged in, redirect to login with return URL
    if 'user_id' not in session:
        session['pending_invite'] = invite_code
        flash('Please login or register to join this trip!', 'info')
        return redirect(url_for('login'))
    
    # Check if user is already the owner
    if trip['user_id'] == session['user_id']:
        flash('You are the owner of this trip!', 'info')
        return redirect(url_for('trip_details', trip_id=trip['id']))
    
    # Add current user to members if not already added
    current_username = session['username']
    if current_username not in trip['members']:
        trip['members'].append(current_username)
        
        # Update the trip in the file
        for i, t in enumerate(trips):
            if t['id'] == trip['id']:
                trips[i] = trip
                break
        
        save_json(TRIPS_FILE, trips)
        flash(f'Successfully joined the trip: {trip["name"]}!', 'success')
    else:
        flash('You are already a member of this trip!', 'info')
    
    return redirect(url_for('trip_details', trip_id=trip['id']))

@app.route('/trip/<int:trip_id>/invite')
def trip_invite(trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    trip = next((t for t in trips if t['id'] == trip_id), None)
    
    if not trip or trip['user_id'] != session['user_id']:
        flash('Trip not found or unauthorized!', 'error')
        return redirect(url_for('dashboard'))
    
    invite_link = request.host_url + 'join-trip/' + trip.get('invite_code', '')
    
    return render_template('trip_invite.html', 
                         trip=trip, 
                         invite_link=invite_link,
                         user=session)

@app.route('/trip/<int:trip_id>')
def trip_details(trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    trip = next((t for t in trips if t['id'] == trip_id), None)
    
    # Allow access if the user owns the trip or is listed as a member
    if not trip or not (trip['user_id'] == session['user_id'] or session.get('username') in trip.get('members', [])):
        flash('Trip not found!', 'error')
        return redirect(url_for('dashboard'))

    # Ensure owner is included in members for proper payer selection and analytics
    owner_username = next((u['username'] for u in load_json(USERS_FILE) if u['id'] == trip['user_id']), None)
    if owner_username and owner_username not in trip.get('members', []):
        trip['members'].insert(0, owner_username)
        for i, t in enumerate(trips):
            if t['id'] == trip['id']:
                trips[i] = trip
                break
        save_json(TRIPS_FILE, trips)
    
    trip_expenses = [e for e in expenses if e['trip_id'] == trip_id]
    
    # Ensure numeric total for template safety
    total_spent = sum(float(e['amount']) for e in trip_expenses)
    
    total_spent = sum(float(e['amount']) for e in trip_expenses)
    remaining = float(trip['budget']) - total_spent
    percent_used = (total_spent / float(trip['budget']) * 100) if float(trip['budget']) > 0 else 0
    
    member_contributions = {}
    for member in trip['members']:
        member_contributions[member] = 0
    
    for expense in trip_expenses:
        if expense['payer'] in member_contributions:
            member_contributions[expense['payer']] += float(expense['amount'])
    
    per_person = total_spent / len(trip['members']) if trip['members'] else 0
    settlements = []
    for member, paid in member_contributions.items():
        balance = paid - per_person
        settlements.append({
            'name': member,
            'paid': paid,
            'should_pay': per_person,
            'balance': balance
        })
    
    trip_stats = {
        'total_spent': total_spent,
        'remaining': remaining,
        'percent_used': percent_used
    }
    
    return render_template('trip_details.html', 
                         trip=trip, 
                         expenses=trip_expenses,
                         trip_stats=trip_stats,
                         settlements=settlements,
                         user=session)

@app.route('/add-expense/<int:trip_id>', methods=['POST'])
def add_expense(trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    expenses = load_json(EXPENSES_FILE)
    
    new_expense = {
        'id': len(expenses) + 1,
        'trip_id': trip_id,
        'date': request.form.get('date'),
        'amount': request.form.get('amount'),
        'payer': request.form.get('payer'),
        'category': request.form.get('category'),
        'description': request.form.get('description'),
        'created_at': datetime.now().isoformat()
    }
    
    expenses.append(new_expense)
    save_json(EXPENSES_FILE, expenses)
    
    flash('Expense added successfully!', 'success')
    return redirect(url_for('trip_details', trip_id=trip_id))

@app.route('/delete-expense/<int:expense_id>/<int:trip_id>')
def delete_expense(expense_id, trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    expenses = load_json(EXPENSES_FILE)
    expenses = [e for e in expenses if e['id'] != expense_id]
    save_json(EXPENSES_FILE, expenses)
    
    flash('Expense deleted successfully!', 'success')
    return redirect(url_for('trip_details', trip_id=trip_id))

@app.route('/delete-trip/<int:trip_id>')
def delete_trip(trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    trips = [t for t in trips if t['id'] != trip_id]
    expenses = [e for e in expenses if e['trip_id'] != trip_id]
    
    save_json(TRIPS_FILE, trips)
    save_json(EXPENSES_FILE, expenses)
    
    flash('Trip deleted successfully!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/analytics/<int:trip_id>')
def analytics(trip_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    trip = next((t for t in trips if t['id'] == trip_id), None)
    
    # Allow analytics view for owner or members
    if not trip or not (trip['user_id'] == session['user_id'] or session.get('username') in trip.get('members', [])):
        flash('Trip not found!', 'error')
        return redirect(url_for('dashboard'))

    # Ensure owner is included in members for contribution calculations
    owner_username = next((u['username'] for u in load_json(USERS_FILE) if u['id'] == trip['user_id']), None)
    if owner_username and owner_username not in trip.get('members', []):
        trip['members'].insert(0, owner_username)
        for i, t in enumerate(trips):
            if t['id'] == trip['id']:
                trips[i] = trip
                break
        save_json(TRIPS_FILE, trips)
    
    trip_expenses = [e for e in expenses if e['trip_id'] == trip_id]
    
    # Compute totals for template safety
    total_spent = sum(float(e['amount']) for e in trip_expenses)
    
    category_data = {}
    for expense in trip_expenses:
        category = expense['category']
        amount = float(expense['amount'])
        category_data[category] = category_data.get(category, 0) + amount
    
    member_contributions = {}
    for member in trip['members']:
        member_contributions[member] = 0
    
    for expense in trip_expenses:
        payer = expense['payer']
        if payer in member_contributions:
            member_contributions[payer] += float(expense['amount'])
    
    daily_spending = {}
    for expense in trip_expenses:
        date = expense['date']
        amount = float(expense['amount'])
        daily_spending[date] = daily_spending.get(date, 0) + amount
    
    return render_template('analytics.html', 
                         trip=trip, 
                         expenses=trip_expenses, 
                         category_data=category_data, 
                         member_contributions=member_contributions,
                         daily_spending=daily_spending,
                         total_spent=total_spent,
                         user=session)

@app.route('/analysis')
def analysis():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    user_trips = [t for t in trips if t['user_id'] == session['user_id']]
    
    all_analysis = []
    for trip in user_trips:
        trip_expenses = [e for e in expenses if e['trip_id'] == trip['id']]
        total_spent = sum(float(e['amount']) for e in trip_expenses)
        total_budget = float(trip['budget'])
        remaining = total_budget - total_spent
        
        # Calculate per person data
        num_members = len(trip['members']) if trip['members'] else 1
        per_person_budget = total_budget / num_members
        equal_split = total_spent / num_members
        per_person_remaining = per_person_budget - equal_split
        
        # Member contributions
        member_contributions = {}
        for member in trip['members']:
            member_contributions[member] = 0
        
        for expense in trip_expenses:
            if expense['payer'] in member_contributions:
                member_contributions[expense['payer']] += float(expense['amount'])
        
        # Member analysis with equal split
        member_analysis = []
        for member in trip['members']:
            paid = member_contributions.get(member, 0)
            should_pay = equal_split
            difference = paid - equal_split
            remaining_budget = per_person_budget - paid
            
            status = 'balanced'
            if difference > 100:
                status = 'overpaid'
            elif difference < -100:
                status = 'underpaid'
            
            member_analysis.append({
                'name': member,
                'contributed': paid,
                'equal_share': equal_split,
                'difference': difference,
                'remaining_budget': remaining_budget,
                'status': status
            })
        
        all_analysis.append({
            'trip': trip,
            'total_budget': total_budget,
            'total_spent': total_spent,
            'total_remaining': remaining,
            'per_person_budget': per_person_budget,
            'equal_split': equal_split,
            'per_person_remaining': per_person_remaining,
            'num_members': num_members,
            'member_analysis': member_analysis
        })
    
    return render_template('analysis.html', analysis_data=all_analysis, user=session)

@app.route('/reports')
def reports():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    trips = load_json(TRIPS_FILE)
    expenses = load_json(EXPENSES_FILE)
    
    user_trips = [t for t in trips if t['user_id'] == session['user_id']]
    
    all_reports = []
    for trip in user_trips:
        trip_expenses = [e for e in expenses if e['trip_id'] == trip['id']]
        total_spent = sum(float(e['amount']) for e in trip_expenses)
        total_budget = float(trip['budget'])
        remaining = total_budget - total_spent
        percent_used = (total_spent / total_budget * 100) if total_budget > 0 else 0
        
        # Generate suggestions
        suggestions = []
        
        # Budget status suggestions
        if percent_used > 100:
            suggestions.append({
                'type': 'danger',
                'icon': '⚠️',
                'title': 'Over Budget!',
                'message': f'You have exceeded your budget by ₹{abs(remaining):.2f}. Immediate cost reduction needed!'
            })
        elif percent_used > 90:
            suggestions.append({
                'type': 'warning',
                'icon': '⚡',
                'title': 'Budget Alert!',
                'message': f'You have spent {percent_used:.1f}% of your budget! Only ₹{remaining:.2f} remaining.'
            })
        elif percent_used > 75:
            suggestions.append({
                'type': 'caution',
                'icon': '💡',
                'title': 'Monitor Spending',
                'message': f'You have used {percent_used:.1f}% of your budget. Consider optimizing remaining expenses.'
            })
        else:
            suggestions.append({
                'type': 'success',
                'icon': '✓',
                'title': 'On Track!',
                'message': f'Great! You are within budget with ₹{remaining:.2f} remaining ({100-percent_used:.1f}% available).'
            })
        
        # Category-wise analysis and suggestions
        category_spending = {}
        for expense in trip_expenses:
            cat = expense['category']
            category_spending[cat] = category_spending.get(cat, 0) + float(expense['amount'])
        
        if category_spending:
            max_category = max(category_spending, key=category_spending.get)
            max_amount = category_spending[max_category]
            max_percent = (max_amount / total_spent * 100) if total_spent > 0 else 0
            
            suggestions.append({
                'type': 'info',
                'icon': '📊',
                'title': 'Top Spending Category',
                'message': f'{max_category}: ₹{max_amount:.2f} ({max_percent:.1f}% of total). Look for savings here.'
            })
            
            # Check for excessive spending in specific categories
            if max_percent > 50:
                suggestions.append({
                    'type': 'warning',
                    'icon': '🎯',
                    'title': 'Improve This!',
                    'message': f'{max_category} is taking {max_percent:.1f}% of expenses. Try to diversify or reduce this category.'
                })
        
        # Daily average and improvement suggestions
        if trip_expenses:
            daily_avg = total_spent / len(trip_expenses)
            suggestions.append({
                'type': 'info',
                'icon': '📅',
                'title': 'Average Per Expense',
                'message': f'₹{daily_avg:.2f} per transaction. Keep expenses below this to stay on track.'
            })
            
            # Check for high-value transactions
            high_expenses = [e for e in trip_expenses if float(e['amount']) > daily_avg * 2]
            if high_expenses:
                suggestions.append({
                    'type': 'caution',
                    'icon': '💰',
                    'title': 'High-Value Expenses',
                    'message': f'Found {len(high_expenses)} expenses significantly above average. Review these for potential savings.'
                })
        
        # Member spending suggestions
        if trip['members']:
            member_spending = {}
            for member in trip['members']:
                member_spending[member] = 0
            
            for expense in trip_expenses:
                if expense['payer'] in member_spending:
                    member_spending[expense['payer']] += float(expense['amount'])
            
            if member_spending:
                top_spender = max(member_spending, key=member_spending.get)
                top_amount = member_spending[top_spender]
                equal_share = total_spent / len(trip['members'])
                
                if top_amount > equal_share * 1.5:
                    suggestions.append({
                        'type': 'info',
                        'icon': '👥',
                        'title': 'Uneven Spending',
                        'message': f'{top_spender} has paid ₹{top_amount:.2f} ({(top_amount/total_spent*100):.1f}% of total). Consider balancing contributions.'
                    })
        
        all_reports.append({
            'trip': trip,
            'total_budget': total_budget,
            'total_spent': total_spent,
            'remaining': remaining,
            'percent_used': percent_used,
            'suggestions': suggestions,
            'category_spending': category_spending,
            'num_expenses': len(trip_expenses)
        })
    
    return render_template('reports.html', reports_data=all_reports, user=session)

@app.route('/api/settings/profile')
def api_settings_profile():
    if 'user_id' not in session:
        return jsonify({'error': 'unauthorized'}), 401
    users = load_json(USERS_FILE)
    user = next((u for u in users if u['id'] == session['user_id']), None)
    if not user:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({
        'name': user.get('full_name', ''),
        'email': user.get('email', ''),
        'username': user.get('username', '')
    })

@app.route('/settings', methods=['GET'])
def settings():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    users = load_json(USERS_FILE)
    user = next((u for u in users if u['id'] == session['user_id']), None)
    return render_template('settings.html', user=session, profile=user, theme=session.get('theme', 'light'))

@app.route('/settings/profile', methods=['POST'])
def settings_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    users = load_json(USERS_FILE)
    user = next((u for u in users if u['id'] == session['user_id']), None)
    if not user:
        flash('User not found', 'error')
        return redirect(url_for('settings'))
    full_name = request.form.get('full_name', '').strip()
    email = request.form.get('email', '').strip()
    username = request.form.get('username', '').strip()
    # Prevent username/email duplicates
    if username and any(u['username'] == username and u['id'] != user['id'] for u in users):
        flash('Username already taken', 'error')
        return redirect(url_for('settings'))
    if email and any(u['email'] == email and u['id'] != user['id'] for u in users):
        flash('Email already in use', 'error')
        return redirect(url_for('settings'))
    if full_name:
        user['full_name'] = full_name
        session['full_name'] = full_name
    if email:
        user['email'] = email
    if username:
        user['username'] = username
        session['username'] = username
    # Persist
    for i, u in enumerate(users):
        if u['id'] == user['id']:
            users[i] = user
            break
    save_json(USERS_FILE, users)
    flash('Profile updated', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/password', methods=['POST'])
def settings_password():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    users = load_json(USERS_FILE)
    user = next((u for u in users if u['id'] == session['user_id']), None)
    if not user:
        flash('User not found', 'error')
        return redirect(url_for('settings'))
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')
    if not check_password(current_password, user['password']):
        flash('Current password is incorrect', 'error')
        return redirect(url_for('settings'))
    if not new_password or new_password != confirm_password:
        flash('New passwords do not match', 'error')
        return redirect(url_for('settings'))
    user['password'] = hash_password(new_password)
    for i, u in enumerate(users):
        if u['id'] == user['id']:
            users[i] = user
            break
    save_json(USERS_FILE, users)
    flash('Password updated', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/theme', methods=['POST'])
def settings_theme():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    theme = request.form.get('theme', 'light')
    session['theme'] = 'dark' if theme == 'dark' else 'light'
    session.permanent = True  # Make session persistent
    flash(f'Theme updated to {session["theme"]}. The change will apply on your next page visit.', 'success')
    return redirect(url_for('settings'))

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully!', 'success')
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)